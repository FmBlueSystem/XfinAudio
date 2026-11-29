"""Read-only library data report (T9/S13).

``python -m xfinaudio.headless.library_report --data-dir DIR [--output FILE]``
lists near-identical artist names, genre tags that disagree with their
``por_genero/<Genre>`` folder, and tracks whose profile analysis did not finish.
It opens the database read-only and writes nothing but a new CSV.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path

import pytest

from xfinaudio.headless import library_report
from xfinaudio.library.models import TrackRecord
from xfinaudio.library.track_repository import TrackRepository

ARTISTS = "artistas casi iguales"
GENRES = "género distinto a la carpeta"
UNANALYZABLE = "archivos que no se pueden analizar"


def _record(path: Path, artist: str, genre: str | None, duration: float = 300.0) -> TrackRecord:
    return TrackRecord(
        path=str(path),
        title=path.stem,
        artist=artist,
        genre=genre,
        bpm=120.0,
        duration=duration,
        metadata_status="complete",
    )


def _build(tmp_path: Path, root_name: str = "por_genero") -> tuple[Path, Path]:
    root = tmp_path / "music" / root_name
    data = tmp_path / "data"
    tracks = {
        "House/House/00s/a.flac": ("Ray Parker Jr.", "House"),
        "House/House/00s/b.flac": ("Ray Parker Jr.", "Rock"),
        "Rock/Rock/80s/c.flac": ("Ray Partker Jr.", "Rock"),
        "Disco/Disco/70s/d.flac": ("Ray Parker Jr", "Disco, Funk & Soul"),
        "Rock/Rock/80s/e.flac": ("Toto", "Rock"),
        "Rock/Rock/80s/f.flac": ("Tito", None),
        "Pop & Dance/Pop/80s/g.flac": ("Madonna", "Pop"),
        # Catalogue codes that differ only in their digits are two different names.
        "House/House/00s/h.flac": ("DJE200101", None),
        "House/House/00s/i.flac": ("DJE200105", None),
    }
    records = []
    for relative, (artist, genre) in tracks.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fLaC-fixture")
        records.append(_record(path, artist, genre))
    records.append(_record(root / "Rock/Rock/80s/short.flac", "Toto", "Rock", duration=40.0))
    (root / "Rock/Rock/80s/short.flac").write_bytes(b"fLaC-fixture")
    TrackRepository(data / "tracks.db").save_scan_results(records)
    (data / "roots.json").write_text(json.dumps([str(root)]), encoding="utf-8")
    connection = sqlite3.connect(data / "tracks.db")
    with connection:
        # Every profile is stored except the edge profile of c.flac (a damaged file)
        # and, for the 40 s track, the edge profile that never applies to it.
        connection.execute(
            "UPDATE tracks SET spectral_profile_json='{}', danceability_profile_json='{}', "
            "edge_spectral_profile_json='{}', key_estimate_json='{}'"
        )
        connection.execute(
            "UPDATE tracks SET edge_spectral_profile_json=NULL WHERE path LIKE '%/c.flac' OR path LIKE '%/short.flac'"
        )
    connection.close()
    return root, data


@pytest.fixture
def library(tmp_path: Path) -> tuple[Path, Path]:
    return _build(tmp_path)


def _rows(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def test_report_lists_near_identical_artists_with_counts_and_example_paths(library, capsys) -> None:
    root, data = library

    assert library_report.main(["--data-dir", str(data)]) == 0

    listed = [row for row in _rows(capsys.readouterr().out) if row["seccion"] == ARTISTS]
    pairs = {(row["artista"], row["otro_artista"]): row for row in listed}
    # Toto/Tito are one edit apart but too short to be a typo; equal names never pair;
    # DJE200101/DJE200105 differ only in a number.
    assert set(pairs) == {
        ("Ray Parker Jr.", "Ray Partker Jr."),
        ("Ray Parker Jr", "Ray Parker Jr."),
        ("Ray Parker Jr", "Ray Partker Jr."),
    }
    typo = pairs[("Ray Parker Jr.", "Ray Partker Jr.")]
    assert typo["tipo"] == "error de escritura"
    assert (typo["pistas"], typo["otras_pistas"]) == ("2", "1")
    assert typo["ruta"] == str(root / "House/House/00s/a.flac")
    assert typo["otra_ruta"] == str(root / "Rock/Rock/80s/c.flac")
    assert pairs[("Ray Parker Jr", "Ray Parker Jr.")]["tipo"] == "mayúsculas, acentos o signos"


def test_short_artists_that_differ_only_in_punctuation_or_accents_are_listed() -> None:
    # Under 6 characters no typo is tolerated, but the repeated-track rule still treats
    # "Toto"/"Toto." and "Björk"/"Bjork" as one artist, so the report must list them.
    tracks = [
        ("/m/a.flac", "Toto"),
        ("/m/b.flac", "Toto."),
        ("/m/c.flac", "Tito"),
        ("/m/d.flac", "Björk"),
        ("/m/e.flac", "Bjork"),
        ("/m/f.flac", "Ray Parker Jr."),
        ("/m/g.flac", "Ray Partker Jr."),
        ("/m/h.flac", "DJE200101"),
        ("/m/i.flac", "DJE200105"),
        ("/m/j.flac", "2Pac feat. Dr. Dre"),
        ("/m/k.flac", "2Pac"),
        ("/m/l.flac", "The Beatles"),
        ("/m/n.flac", "Beatles"),
    ]

    rows = library_report.artist_rows(tracks)

    assert {(row["artista"], row["otro_artista"], row["tipo"]) for row in rows} == {
        ("Toto", "Toto.", "mayúsculas, acentos o signos"),
        ("Bjork", "Björk", "mayúsculas, acentos o signos"),
        ("Ray Parker Jr.", "Ray Partker Jr.", "error de escritura"),
        # One leading article apart is a folding difference, not a typo.
        ("Beatles", "The Beatles", "mayúsculas, acentos o signos"),
    }


def test_report_lists_genre_tags_that_disagree_with_their_folder(library, capsys) -> None:
    root, data = library

    assert library_report.main(["--data-dir", str(data)]) == 0

    captured = capsys.readouterr()
    listed = [row for row in _rows(captured.out) if row["seccion"] == GENRES]
    # "Disco, Funk & Soul" names Disco and "Pop" is part of "Pop & Dance": both agree.
    # A track without a genre tag has nothing to disagree with.
    assert [(row["genero"], row["carpeta"], row["ruta"]) for row in listed] == [
        ("Rock", "House", str(root / "House/House/00s/b.flac"))
    ]
    assert "Género distinto a la carpeta: 1 pista" in captured.err


def test_report_lists_tracks_whose_profile_is_missing_and_skips_short_edge_tracks(library, capsys) -> None:
    root, data = library

    assert library_report.main(["--data-dir", str(data)]) == 0

    captured = capsys.readouterr()
    listed = [row for row in _rows(captured.out) if row["seccion"] == UNANALYZABLE]
    assert [(row["analisis_que_faltan"], row["ruta"]) for row in listed] == [
        ("bordes de entrada y salida", str(root / "Rock/Rock/80s/c.flac"))
    ]
    assert "Archivos que no se pueden analizar: 1 pista" in captured.err
    assert "Artistas casi iguales: 3 pares" in captured.err


def test_genre_section_does_not_apply_without_a_por_genero_root(tmp_path: Path, capsys) -> None:
    _, data = _build(tmp_path, root_name="musica")

    assert library_report.main(["--data-dir", str(data)]) == 0

    captured = capsys.readouterr()
    assert not [row for row in _rows(captured.out) if row["seccion"] == GENRES]
    assert "Género distinto a la carpeta: no aplica" in captured.err


def test_report_never_writes_to_the_database_or_the_music(library, tmp_path: Path, capsys) -> None:
    root, data = library
    music = sorted(path for path in root.rglob("*") if path.is_file())
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in [*music, data / "tracks.db"]}
    data_files = sorted(path.name for path in data.iterdir())
    output = tmp_path / "informe.csv"

    assert library_report.main(["--data-dir", str(data), "--output", str(output)]) == 0

    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in before} == before
    # No -wal, -shm or journal appears: the database was opened read-only.
    assert sorted(path.name for path in data.iterdir()) == data_files
    assert len(_rows(output.read_text(encoding="utf-8"))) == 5
    assert f"Informe guardado en {output}" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["tracks.db", "tracks.db-wal", "tracks.db.schema-v7.bak"])
def test_report_output_refuses_the_library_database_files(library, capsys, name: str) -> None:
    _, data = library
    target = data / name
    existed = target.exists()
    db_before = (data / "tracks.db").read_bytes()

    assert library_report.main(["--data-dir", str(data), "--output", str(target)]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "es un archivo de la biblioteca" in captured.err
    assert (data / "tracks.db").read_bytes() == db_before
    assert target.exists() is existed


def test_report_output_refuses_an_existing_file(library, capsys) -> None:
    root, data = library
    target = root / "House/House/00s/a.flac"
    before = (target.read_bytes(), target.stat().st_mtime_ns)

    assert library_report.main(["--data-dir", str(data), "--output", str(target)]) == 2

    assert "ya existe" in capsys.readouterr().err
    assert (target.read_bytes(), target.stat().st_mtime_ns) == before


def test_report_refusals_name_the_report_not_the_list(library, capsys) -> None:
    root, data = library
    existing = root / "House/House/00s/a.flac"

    assert library_report.main(["--data-dir", str(data), "--output", str(data / "tracks.db")]) == 2
    library_err = capsys.readouterr().err
    assert library_report.main(["--data-dir", str(data), "--output", str(existing)]) == 2
    existing_err = capsys.readouterr().err

    assert library_err.startswith(f"No se guardó el informe: {data / 'tracks.db'} es un archivo de la biblioteca")
    assert existing_err.startswith(f"No se guardó el informe: {existing} ya existe.")
    assert "la lista" not in library_err + existing_err


def test_report_reports_a_missing_database(tmp_path: Path, capsys) -> None:
    assert library_report.main(["--data-dir", str(tmp_path)]) == 2

    assert "No hay biblioteca en" in capsys.readouterr().err
    assert not (tmp_path / "tracks.db").exists()


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("relative", ["docs/library-report.md", "README.md"])
def test_report_docs_show_a_runnable_command(relative: str) -> None:
    text = (ROOT / relative).read_text(encoding="utf-8")

    assert any(
        "xfinaudio.headless.library_report --data-dir" in line and "--output informe-biblioteca.csv" in line
        for line in text.splitlines()
    )
