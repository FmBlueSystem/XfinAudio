"""Read-only list of tracks whose Mixed In Key and Serato BPM disagree by a ratio.

Usage::

    python -m xfinaudio.headless.bpm_review --data-dir DIR [--output FILE.csv]

The app's BPM is Mixed In Key's (``tracks.bpm``); Serato's is the terminal BPM
of its own beatgrid, stored by the scan as ``tracks.serato_bpm``. A track is
listed when, on the raw pair (``lo`` <= ``hi``), the values are not within 2 %
of each other and ``hi / lo`` is 2 within 2 % (``doble/mitad``) or 1.5 within
2 % (``2/3 o 3/2``). These are the cases where one program counts half or
double the beats of the other, or hears a triplet feel, so the DJ decides which
tempo is right.

The database is opened with SQLite ``mode=ro``: no migration, backup or write
happens there, and no tag is written into any music file. The only write is the
CSV file named by ``--output``; without it the list goes to standard output.
That file must not exist yet: it is created exclusively, so the command never
replaces a file, and the library's own database files (``tracks.db`` and its
``-wal``, ``-shm``, ``-journal`` and ``.bak`` companions) are refused under any
alias, such as a symlink or a relative path.
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from xfinaudio.exporting.csv_safety import spreadsheet_safe_text

RATIO_TOLERANCE = 0.02
HALF_DOUBLE = "doble/mitad"
TWO_THIRDS = "2/3 o 3/2"
COLUMNS: tuple[str, ...] = (
    "tipo",
    "bpm_mixed_in_key",
    "bpm_serato",
    "proporcion",
    "marcadores_serato",
    "artista",
    "titulo",
    "ruta",
)
_KIND_ORDER = {HALF_DOUBLE: 0, TWO_THIRDS: 1}


def disagreement_kind(mixed_in_key_bpm: float, serato_bpm: float) -> str | None:
    """Return the review category for one BPM pair, or ``None`` when not listed."""
    if not (mixed_in_key_bpm > 0 and serato_bpm > 0):
        return None
    low, high = sorted((mixed_in_key_bpm, serato_bpm))
    if (high - low) / low <= RATIO_TOLERANCE:
        return None
    ratio = high / low
    if abs(ratio / 2.0 - 1.0) <= RATIO_TOLERANCE:
        return HALF_DOUBLE
    if abs(ratio / 1.5 - 1.0) <= RATIO_TOLERANCE:
        return TWO_THIRDS
    return None


class ReviewError(Exception):
    """A user-facing reason the list cannot be built."""


def connect_read_only(db_path: Path) -> sqlite3.Connection:
    """Open ``tracks.db`` with SQLite ``mode=ro``: no migration, journal or write can happen."""
    if not db_path.is_file():
        raise ReviewError(f"No hay biblioteca en {db_path}. Escanea tu música en XfinAudio primero.")
    return sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)


def _exists_message(output: Path, noun: str) -> str:
    return f"No se guardó {noun}: {output} ya existe. Elige un archivo nuevo; este comando no reemplaza archivos."


def open_new_output(output: Path, noun: str = "la lista") -> TextIO:
    """Create ``output`` exclusively, so a file that appeared after the check is never replaced.

    ``noun`` names what was not saved in the refusal («la lista», «el informe»).
    """
    try:
        return output.open("x", encoding="utf-8", newline="")
    except FileExistsError as error:
        raise ReviewError(_exists_message(output, noun)) from error


def review_rows(db_path: Path) -> list[dict[str, str]]:
    """Read the listed tracks from ``tracks.db`` without writing to it."""
    connection = connect_read_only(db_path)
    try:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(tracks)")}
        if not {"serato_bpm", "tempo_marker_count"} <= columns:
            raise ReviewError(
                "Esta biblioteca no tiene todavía el BPM de Serato. "
                "Abre XfinAudio y vuelve a escanear la biblioteca; después repite este comando."
            )
        found = connection.execute(
            "SELECT path, title, artist, bpm, serato_bpm, tempo_marker_count FROM tracks "
            "WHERE bpm > 0 AND serato_bpm > 0 ORDER BY path"
        ).fetchall()
    except sqlite3.Error as error:
        raise ReviewError(f"No se pudo leer la biblioteca: {error}") from error
    finally:
        connection.close()
    rows = []
    for path, title, artist, bpm, serato_bpm, markers in found:
        kind = disagreement_kind(bpm, serato_bpm)
        if kind is None:
            continue
        rows.append(
            {
                "tipo": kind,
                "bpm_mixed_in_key": str(round(bpm, 3)),
                "bpm_serato": str(round(serato_bpm, 3)),
                "proporcion": str(round(max(bpm, serato_bpm) / min(bpm, serato_bpm), 3)),
                "marcadores_serato": "" if markers is None else str(markers),
                "artista": spreadsheet_safe_text(artist or ""),
                "titulo": spreadsheet_safe_text(title or Path(path).stem),
                "ruta": spreadsheet_safe_text(path),
            }
        )
    rows.sort(key=lambda row: (_KIND_ORDER[row["tipo"]], row["ruta"]))
    return rows


def _is_library_file(output: Path, data_dir: Path) -> bool:
    """Whether ``output`` resolves to ``tracks.db`` or one of its companion files."""
    resolved = output.resolve()
    if resolved.parent != data_dir.resolve():
        return False
    name = resolved.name
    return (
        name == "tracks.db"
        or name in {"tracks.db-wal", "tracks.db-shm", "tracks.db-journal"}
        or (name.startswith("tracks.db.") and name.endswith(".bak"))
    )


def check_output(output: Path, data_dir: Path, noun: str = "la lista") -> None:
    """Refuse the library's own database files and any existing path as the output file.

    ``noun`` names what was not saved in the refusal («la lista», «el informe»).
    """
    if _is_library_file(output, data_dir):
        raise ReviewError(
            f"No se guardó {noun}: {output} es un archivo de la biblioteca de XfinAudio. Elige otro nombre para el CSV."
        )
    if output.exists() or output.is_symlink():
        raise ReviewError(_exists_message(output, noun))


def write_rows(rows: list[dict[str, str]], stream: TextIO) -> None:
    writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m xfinaudio.headless.bpm_review",
        description=(
            "Lista para revisar a mano los temas cuyo BPM de Mixed In Key y el de la grilla de Serato "
            "no coinciden por una proporción: doble/mitad (2 a 1) o 2/3 o 3/2, con un margen del 2 %. "
            "Muestra los dos valores y la ruta del archivo. Solo lee la biblioteca: no escribe etiquetas "
            "en los archivos de música ni cambia la base de datos."
        ),
    )
    parser.add_argument(
        "--data-dir",
        required=True,
        type=Path,
        help="Carpeta de datos de XfinAudio, la que contiene tracks.db.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help=(
            "Guarda la lista en este archivo CSV (UTF-8), que no debe existir: nunca se reemplaza un archivo. "
            "Sin esta opción se muestra en pantalla."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.output is not None:
            check_output(args.output, args.data_dir)
        rows = review_rows(args.data_dir / "tracks.db")
    except ReviewError as error:
        print(error, file=sys.stderr)
        return 2
    if args.output is None:
        write_rows(rows, sys.stdout)
    else:
        try:
            handle = open_new_output(args.output)
        except ReviewError as error:
            print(error, file=sys.stderr)
            return 2
        with handle:
            write_rows(rows, handle)
        print(f"{len(rows)} temas para revisar guardados en {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
