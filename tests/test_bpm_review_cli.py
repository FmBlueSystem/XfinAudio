"""Read-only review list of Mixed In Key vs Serato BPM octave disagreements (S3).

``python -m xfinaudio.headless.bpm_review --data-dir DIR [--output FILE]`` lists
the tracks whose Mixed In Key BPM and Serato beatgrid BPM disagree as
half/double (ratio 2 within 2 %) or as 2/3-3/2 (ratio 1.5 within 2 %). It opens
the database read-only and never writes to music files.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from pathlib import Path

import pytest

from xfinaudio.headless import bpm_review
from xfinaudio.library.models import TrackRecord
from xfinaudio.library.track_repository import TrackRepository


def record(path: Path, bpm: float | None, serato: float | None, *, markers: int | None = 1) -> TrackRecord:
    return TrackRecord(
        path=str(path),
        title=path.stem,
        artist="DJ",
        bpm=bpm,
        metadata_status="complete",
        serato_bpm=serato,
        tempo_marker_count=markers,
        tempo_variable=(markers or 0) > 1,
    )


@pytest.fixture
def library(tmp_path: Path) -> tuple[Path, Path]:
    music = tmp_path / "music"
    music.mkdir()
    data = tmp_path / "data"
    names = {
        "half.flac": (78.0, 156.0),
        "double.flac": (150.0, 75.5),
        "third.flac": (100.0, 150.0),
        "two_thirds.flac": (126.0, 84.0),
        "agree.flac": (120.0, 121.0),
        "other.flac": (120.0, 131.0),
        "no_serato.flac": (120.0, None),
    }
    for name in names:
        (music / name).write_bytes(b"fLaC-fixture")
    TrackRepository(data / "tracks.db").save_scan_results(
        [record(music / name, bpm, serato) for name, (bpm, serato) in names.items()]
    )
    return music, data


def rows(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def test_review_lists_only_octave_and_two_thirds_disagreements(library, capsys) -> None:
    music, data = library

    assert bpm_review.main(["--data-dir", str(data)]) == 0

    listed = rows(capsys.readouterr().out)
    assert [(row["tipo"], Path(row["ruta"]).name) for row in listed] == [
        ("doble/mitad", "double.flac"),
        ("doble/mitad", "half.flac"),
        ("2/3 o 3/2", "third.flac"),
        ("2/3 o 3/2", "two_thirds.flac"),
    ]
    half = next(row for row in listed if row["ruta"].endswith("half.flac"))
    assert half == {
        "tipo": "doble/mitad",
        "bpm_mixed_in_key": "78.0",
        "bpm_serato": "156.0",
        "proporcion": "2.0",
        "marcadores_serato": "1",
        "artista": "DJ",
        "titulo": "half",
        "ruta": str(music / "half.flac"),
    }


def test_review_export_writes_only_the_requested_file(library, tmp_path: Path, capsys) -> None:
    music, data = library
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in music.iterdir()}
    db_before = (data / "tracks.db").read_bytes()
    data_files_before = sorted(path.name for path in data.iterdir())
    output = tmp_path / "revisar-bpm.csv"

    assert bpm_review.main(["--data-dir", str(data), "--output", str(output)]) == 0

    assert len(rows(output.read_text(encoding="utf-8"))) == 4
    assert "4 temas para revisar" in capsys.readouterr().err
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in music.iterdir()} == before
    assert (data / "tracks.db").read_bytes() == db_before
    assert sorted(path.name for path in data.iterdir()) == data_files_before


def test_review_refuses_a_database_without_tempo_columns(tmp_path: Path, capsys) -> None:
    data = tmp_path / "data"
    data.mkdir()
    with sqlite3.connect(data / "tracks.db") as db:
        db.execute("CREATE TABLE tracks (path TEXT PRIMARY KEY, bpm REAL)")
        db.execute("PRAGMA user_version = 7")
    before = (data / "tracks.db").read_bytes()

    assert bpm_review.main(["--data-dir", str(data)]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Abre XfinAudio y vuelve a escanear" in captured.err
    assert (data / "tracks.db").read_bytes() == before


def test_review_reports_a_missing_database(tmp_path: Path, capsys) -> None:
    assert bpm_review.main(["--data-dir", str(tmp_path / "nowhere")]) == 2
    assert "No hay biblioteca" in capsys.readouterr().err
    assert not (tmp_path / "nowhere").exists()


def test_review_help_describes_the_command(capsys) -> None:
    with pytest.raises(SystemExit) as exit_info:
        bpm_review.main(["--help"])

    assert exit_info.value.code == 0
    text = capsys.readouterr().out
    assert "--data-dir" in text and "--output" in text
    assert "doble/mitad" in text and "no escribe" in text
