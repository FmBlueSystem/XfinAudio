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


# --- --output never replaces a file (PR #409 review) --------------------------


def _refused(capsys, argv: list[str], expected: str) -> None:
    assert bpm_review.main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "No se guardó la lista" in captured.err
    assert expected in captured.err


@pytest.mark.parametrize("name", ["tracks.db", "tracks.db-wal", "tracks.db-shm", "tracks.db.schema-v7.bak"])
def test_review_output_refuses_the_library_database_files(library, capsys, name: str) -> None:
    _, data = library
    target = data / name
    existed = target.exists()
    before = target.read_bytes() if existed else None
    db_before = (data / "tracks.db").read_bytes()

    _refused(capsys, ["--data-dir", str(data), "--output", str(target)], "es un archivo de la biblioteca")

    assert (data / "tracks.db").read_bytes() == db_before
    assert target.exists() is existed
    if existed:
        assert target.read_bytes() == before


def test_review_output_refuses_a_relative_alias_of_the_database(library, capsys, monkeypatch) -> None:
    _, data = library
    db_before = (data / "tracks.db").read_bytes()
    (data / "sub").mkdir()
    monkeypatch.chdir(data / "sub")

    _refused(capsys, ["--data-dir", str(data), "--output", "../tracks.db"], "es un archivo de la biblioteca")

    assert (data / "tracks.db").read_bytes() == db_before


def test_review_output_refuses_a_symlink_to_the_database(library, tmp_path: Path, capsys) -> None:
    _, data = library
    db_before = (data / "tracks.db").read_bytes()
    link = tmp_path / "lista.csv"
    link.symlink_to(data / "tracks.db")

    _refused(capsys, ["--data-dir", str(data), "--output", str(link)], "es un archivo de la biblioteca")

    assert (data / "tracks.db").read_bytes() == db_before
    assert link.is_symlink()


def test_review_output_refuses_an_existing_file(library, capsys) -> None:
    music, data = library
    target = music / "half.flac"
    before = (target.read_bytes(), target.stat().st_mtime_ns)

    _refused(capsys, ["--data-dir", str(data), "--output", str(target)], "ya existe")

    assert (target.read_bytes(), target.stat().st_mtime_ns) == before


def test_review_output_creates_a_new_file(library, tmp_path: Path, capsys) -> None:
    _, data = library
    output = tmp_path / "nueva" / "lista.csv"
    output.parent.mkdir()

    assert bpm_review.main(["--data-dir", str(data), "--output", str(output)]) == 0

    assert len(rows(output.read_text(encoding="utf-8"))) == 4
    assert "4 temas para revisar guardados en" in capsys.readouterr().err


# --- docs: copy-paste runnable command (PR #409 review) ------------------------

ROOT = Path(__file__).resolve().parents[1]
REVIEW_DOCS = ("docs/bpm-variable-and-review.md", "README.md", "docs/release-notes-v2.42.0.md")


@pytest.mark.parametrize("relative", REVIEW_DOCS)
def test_review_docs_show_a_runnable_command_without_brackets(relative: str) -> None:
    text = (ROOT / relative).read_text(encoding="utf-8")
    commands = [line for line in text.splitlines() if "xfinaudio.headless.bpm_review --data-dir" in line]

    assert commands, f"{relative} documents the review command"
    assert "[--output" not in text, f"{relative}: a bracketed option breaks copy-paste"
    assert any("--output revisar-bpm.csv" in line for line in commands)


def test_review_docs_say_output_is_optional_and_never_replaces_a_file() -> None:
    doc = (ROOT / "docs/bpm-variable-and-review.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "`--output` is optional" in doc and "must not exist yet" in doc
    assert "`--output` is optional" in readme and "must not exist yet" in readme
    assert "`--output` es opcional" in readme and "no debe existir" in readme
