"""Read-only report of library data worth fixing by hand (T9/S13).

Usage::

    python -m xfinaudio.headless.library_report --data-dir DIR [--output FILE.csv]

Three sections, one CSV with a ``seccion`` column:

- ``artistas casi iguales``: two artist names that are not written exactly the
  same but that the repeated-track rule of ``quality/duplicate_tracks.py``
  treats as one artist (``Ray Partker Jr.`` and ``Ray Parker Jr.``). ``tipo``
  says whether the names differ by a typo (``error de escritura``) or only by
  case, accents or punctuation. Each row gives both track counts and one
  example path per name.
- ``género distinto a la carpeta``: under a library root named ``por_genero``
  the first folder is the genre (``…/por_genero/<Genre>/…``). A track is listed
  when its genre tag names neither that folder nor one part of it: tags and
  folders are split on ``,`` and ``&``, so ``Disco, Funk & Soul`` agrees with
  ``Disco`` and ``Pop`` with ``Pop & Dance``. A track without a genre tag is not
  listed. Without such a root the section does not apply.
- ``archivos que no se pueden analizar``: tracks with a spectral, danceability
  or edge profile still missing (the edge profile only for tracks of 65 s or
  more). After «Completar perfiles» has run, these are the files the analysis
  could not decode; before it, they are simply pending.

It reuses the safety of ``headless/bpm_review.py``: the database is opened
with SQLite ``mode=ro``, the library's own database files and any existing
path are refused as output, and the CSV is created exclusively. Nothing else
is written: no database, no tag, no music file. Summary lines go to standard
error; the CSV goes to ``--output`` or, without it, to standard output.
"""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from itertools import combinations
from pathlib import Path
from typing import TextIO

from xfinaudio.audio.spectral_profile import edge_profile_not_applicable
from xfinaudio.exporting.csv_safety import spreadsheet_safe_text
from xfinaudio.headless.bpm_review import ReviewError, check_output, connect_read_only, open_new_output
from xfinaudio.library.duplicate_grouping import (
    _normalize_artist_for_playlist_key,
    normalize_artist_for_playlist_grouping,
)
from xfinaudio.quality.duplicate_tracks import _artist_comparison_form, _artist_edit_allowance, _artists_match

ARTISTS = "artistas casi iguales"
GENRES = "género distinto a la carpeta"
UNANALYZABLE = "archivos que no se pueden analizar"
TYPO = "error de escritura"
SPELLING = "mayúsculas, acentos o signos"
GENRE_ROOT_NAME = "por_genero"
COLUMNS: tuple[str, ...] = (
    "seccion",
    "tipo",
    "artista",
    "otro_artista",
    "pistas",
    "otras_pistas",
    "genero",
    "carpeta",
    "analisis_que_faltan",
    "ruta",
    "otra_ruta",
)
_STAGE_NAMES = (
    ("spectral_profile_json", "perfil espectral"),
    ("danceability_profile_json", "bailabilidad"),
    ("edge_spectral_profile_json", "bordes de entrada y salida"),
)
Row = dict[str, str]


# What the shared output refusals of bpm_review name as not saved.
REPORT_NOUN = "el informe"


def _row(section: str, **values: str) -> Row:
    return {column: spreadsheet_safe_text(values.get(column, "")) for column in COLUMNS} | {"seccion": section}


def _deletions(text: str, depth: int) -> set[str]:
    """Every string ``text`` becomes after deleting up to ``depth`` characters."""
    found = {text}
    frontier = {text}
    for _ in range(depth):
        frontier = {item[:index] + item[index + 1 :] for item in frontier for index in range(len(item))}
        found |= frontier
    return found


def _plain_letters(name: str) -> str:
    """Only letters and digits, without case or accents: what is left when a name differs by more."""
    folded = unicodedata.normalize("NFKD", _artist_comparison_form(name.casefold().replace("&", " ")))
    return "".join(char for char in folded if char.isalnum())


def _differ_only_in_digits(left: str, right: str) -> bool:
    """Catalogue codes such as DJE200101 and DJE200105 are different names, not a typo."""
    has_digits = any(char.isdigit() for char in left) and any(char.isdigit() for char in right)
    return has_digits and [c for c in left if not c.isdigit()] == [c for c in right if not c.isdigit()]


def artist_rows(tracks: Iterable[tuple[str, str]]) -> list[Row]:
    """Pairs of differently written artists that the tolerant duplicate rule treats as one."""
    counts: dict[str, int] = defaultdict(int)
    example: dict[str, str] = {}
    for path, artist in sorted(tracks):
        counts[artist] += 1
        example.setdefault(artist, path)
    by_form: dict[str, list[str]] = defaultdict(list)
    key_of: dict[str, str] = {}
    for artist in counts:
        form = normalize_artist_for_playlist_grouping(artist)
        # A name the normalizer shortened (a "feat." credit, "Mix by ...") is a credit, not a
        # spelling: "2Pac feat. Dr. Dre" is not a typo of "2Pac", so only whole names pair.
        if form and _plain_letters(form) == _plain_letters(artist):
            # Index by the folded form the repeated-track rule compares (accents, punctuation
            # and one leading article gone), so "Toto"/"Toto." and "Björk"/"Bjork" share a key.
            folded = _artist_comparison_form(_normalize_artist_for_playlist_key(artist))
            if folded:
                by_form[folded].append(artist)
                key_of[artist] = folded
    pairs: set[tuple[str, str]] = set()
    # Symmetric-deletion index: two names within the edit allowance share a deletion
    # variant, so only those candidates reach the exact comparison.
    index: dict[str, set[str]] = defaultdict(set)
    for form in by_form:
        for variant in _deletions(form, _artist_edit_allowance(len(form))):
            index[variant].add(form)
    for forms in index.values():
        for left, right in combinations(sorted(forms), 2):
            if _artists_match(left, right) and not _differ_only_in_digits(left, right):
                pairs |= {(min(a, b), max(a, b)) for a in by_form[left] for b in by_form[right]}
    for names in by_form.values():
        pairs |= {(min(a, b), max(a, b)) for a, b in combinations(names, 2)}
    rows = []
    for left, right in sorted(pairs):
        # Same letters, or the same folded key (only a leading article apart): not a typo.
        same_form = _plain_letters(left) == _plain_letters(right) or key_of[left] == key_of[right]
        rows.append(
            _row(
                ARTISTS,
                tipo=SPELLING if same_form else TYPO,
                artista=left,
                otro_artista=right,
                pistas=str(counts[left]),
                otras_pistas=str(counts[right]),
                ruta=example[left],
                otra_ruta=example[right],
            )
        )
    return rows


def _genre_name(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name.casefold())
    return " ".join("".join(char for char in folded if not unicodedata.combining(char)).split())


def _genre_parts(name: str) -> set[str]:
    whole = _genre_name(name)
    return {whole} | {" ".join(part.split()) for part in whole.replace("&", ",").split(",") if part.strip()}


def genres_agree(tag: str, folder: str) -> bool:
    """Whether a genre tag names its folder, or one of them names a part of the other."""
    return _genre_name(folder) in _genre_parts(tag) or _genre_name(tag) in _genre_parts(folder)


def genre_rows(tracks: Iterable[tuple[str, str | None]], roots: Sequence[Path]) -> list[Row] | None:
    """Tracks whose genre tag disagrees with their first folder, or ``None`` when no root is a ``por_genero``."""
    genre_roots = [root for root in roots if root.name.casefold() == GENRE_ROOT_NAME]
    if not genre_roots:
        return None
    rows = []
    for path, genre in sorted(tracks, key=lambda item: item[0]):
        if not genre or not genre.strip():
            continue
        for root in genre_roots:
            try:
                relative = Path(path).relative_to(root)
            except ValueError:
                continue
            if len(relative.parts) > 1 and not genres_agree(genre, relative.parts[0]):
                rows.append(_row(GENRES, genero=genre, carpeta=relative.parts[0], ruta=path))
            break
    return rows


def unanalyzable_rows(tracks: Iterable[tuple[str, float | None, tuple[bool, ...]]]) -> list[Row]:
    """Tracks with an applicable profile still missing; ``missing`` follows ``_STAGE_NAMES``."""
    rows = []
    for path, duration, missing in sorted(tracks, key=lambda item: item[0]):
        names = [
            name
            for (column, name), absent in zip(_STAGE_NAMES, missing, strict=True)
            if absent and not (column == "edge_spectral_profile_json" and edge_profile_not_applicable(duration))
        ]
        if names:
            rows.append(_row(UNANALYZABLE, analisis_que_faltan=", ".join(names), ruta=path))
    return rows


def _roots(data_dir: Path) -> list[Path]:
    try:
        stored = json.loads((data_dir / "roots.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [Path(item) for item in stored if isinstance(item, str)] if isinstance(stored, list) else []


def build_report(data_dir: Path) -> tuple[list[Row], list[Row] | None, list[Row]]:
    """Read the three sections from ``tracks.db`` and ``roots.json`` without writing anything."""
    connection = connect_read_only(data_dir / "tracks.db")
    try:
        found = connection.execute(
            "SELECT path, artist, genre, duration, "
            + ", ".join(f"{column} IS NULL" for column, _ in _STAGE_NAMES)
            + " FROM tracks ORDER BY path"
        ).fetchall()
    except sqlite3.Error as error:
        raise ReviewError(f"No se pudo leer la biblioteca: {error}") from error
    finally:
        connection.close()
    artists = artist_rows((path, artist) for path, artist, *_ in found if artist and artist.strip())
    genres = genre_rows(((path, genre) for path, _, genre, *_ in found), _roots(data_dir))
    unanalyzable = unanalyzable_rows(
        (path, duration, tuple(bool(flag) for flag in flags)) for path, _, _, duration, *flags in found
    )
    return artists, genres, unanalyzable


def _tracks(count: int) -> str:
    return f"{count} pista" if count == 1 else f"{count} pistas"


def summary_lines(artists: list[Row], genres: list[Row] | None, unanalyzable: list[Row]) -> list[str]:
    pairs = f"{len(artists)} par" if len(artists) == 1 else f"{len(artists)} pares"
    genre_line = (
        f"Género distinto a la carpeta: no aplica (ninguna carpeta de la biblioteca se llama {GENRE_ROOT_NAME})"
        if genres is None
        else f"Género distinto a la carpeta: {_tracks(len(genres))}"
    )
    return [
        f"Artistas casi iguales: {pairs}",
        genre_line,
        f"Archivos que no se pueden analizar: {_tracks(len(unanalyzable))} "
        "(perfiles que faltan; si «Completar perfiles» todavía no corrió, están pendientes)",
    ]


def write_rows(rows: list[Row], stream: TextIO) -> None:
    writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m xfinaudio.headless.library_report",
        description=(
            "Informe de datos de la biblioteca para corregir a mano: artistas casi iguales (errores de escritura), "
            "género distinto a la carpeta por_genero y archivos que no se pueden analizar. Solo lee la biblioteca: "
            "no escribe etiquetas en los archivos de música ni cambia la base de datos."
        ),
    )
    parser.add_argument(
        "--data-dir", required=True, type=Path, help="Carpeta de datos de XfinAudio, la que contiene tracks.db."
    )
    parser.add_argument(
        "--output",
        type=Path,
        help=(
            "Guarda el informe en este archivo CSV (UTF-8), que no debe existir: nunca se reemplaza un archivo. "
            "Sin esta opción se muestra en pantalla."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.output is not None:
            check_output(args.output, args.data_dir, REPORT_NOUN)
        artists, genres, unanalyzable = build_report(args.data_dir)
        rows = [*artists, *(genres or []), *unanalyzable]
        handle = None if args.output is None else open_new_output(args.output, REPORT_NOUN)
    except ReviewError as error:
        print(error, file=sys.stderr)
        return 2
    if handle is None:
        write_rows(rows, sys.stdout)
    else:
        with handle:
            write_rows(rows, handle)
    for line in summary_lines(artists, genres, unanalyzable):
        print(line, file=sys.stderr)
    if args.output is not None:
        print(f"Informe guardado en {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
