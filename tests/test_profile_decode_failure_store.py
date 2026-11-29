"""Covers T3 items 2, 3, 4 and A1."""

import json
import sqlite3
from pathlib import Path

import pytest

from xfinaudio.headless.backend import BackendError
from xfinaudio.headless.legacy_validation import rebuild_tracks
from xfinaudio.library.track_repository import TrackRepository, _identity_from_json

IDENT = (
    ((16777229, 2), (16777229, 184620954)),
    16777229,
    250799286,
    23,
    1795980549093588871,
    1795980549093588872,
)


def test_identity_json_round_trip_keeps_nested_tuples_and_big_ints():
    back = _identity_from_json(json.dumps(IDENT))
    assert isinstance(back[0], tuple)
    assert back == IDENT and type(back[0][0]) is tuple and all(type(x) is int for x in back[1:])


def test_changed_identity_resets_every_stage(tmp_path: Path):
    repo = TrackRepository(tmp_path / "tracks.db")
    repo.record_decode_failure("/m/a.flac", "edge", IDENT)
    repo.record_decode_failure("/m/a.flac", "spectral", IDENT)
    new = IDENT[:3] + (24,) + IDENT[4:]
    assert repo.record_decode_failure("/m/a.flac", "edge", new) == 1
    assert repo.load_decode_failures() == {"/m/a.flac": (new, {"edge": 1})}


def _source(tmp_path: Path, *sql: str) -> bytes:
    db = tmp_path / "src.db"
    repo = TrackRepository(db)
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO tracks (path, metadata_status) VALUES ('/m/a.flac', 'complete')")
    repo.record_decode_failure("/m/a.flac", "edge", IDENT)
    with sqlite3.connect(db) as c:
        for q in sql:
            c.execute(q)
    return db.read_bytes()


def test_legacy_import_accepts_marker_table_but_never_imports_its_rows(tmp_path: Path):
    out, count, _ = rebuild_tracks(_source(tmp_path))
    target = sqlite3.connect(":memory:")
    target.deserialize(out)
    assert count == 1
    assert target.execute("SELECT count(*) FROM profile_decode_failures").fetchone()[0] == 0


@pytest.mark.parametrize(
    "sql",
    [
        ["CREATE TABLE evil (x)"],
        ["ALTER TABLE profile_decode_failures ADD COLUMN extra TEXT"],
        ["CREATE INDEX evil_idx ON profile_decode_failures(stage)"],
        ["CREATE TRIGGER t AFTER INSERT ON profile_decode_failures BEGIN DELETE FROM tracks; END"],
        ['CREATE TABLE "profile_decode_failures); DROP TABLE tracks; --" (x)'],
        [
            "DROP TABLE profile_decode_failures",
            "CREATE TABLE profile_decode_failures (stage TEXT NOT NULL, path TEXT NOT NULL, "
            "file_identity_json TEXT NOT NULL, failed_runs INTEGER NOT NULL CHECK(failed_runs > 0), "
            "PRIMARY KEY (path, stage))",
        ],
        ["DROP TABLE profile_decode_failures", "CREATE VIEW profile_decode_failures AS SELECT 1"],
    ],
)
def test_legacy_import_rejects_tampered_marker_schema(tmp_path: Path, sql):
    with pytest.raises(BackendError):
        rebuild_tracks(_source(tmp_path, *sql))


def test_migration_is_idempotent_and_keeps_version(tmp_path: Path):
    db = tmp_path / "tracks.db"
    TrackRepository(db)

    def dump():
        return sorted(sqlite3.connect(db).execute("SELECT type, name, sql FROM sqlite_master").fetchall(), key=str)

    first = dump()
    TrackRepository(db)
    assert dump() == first
    assert sqlite3.connect(db).execute("PRAGMA user_version").fetchone()[0] == 9


def test_a_non_integer_stored_run_count_does_not_break_loading(tmp_path: Path):  # A1: RED today
    repo = TrackRepository(tmp_path / "tracks.db")
    with sqlite3.connect(tmp_path / "tracks.db") as c:
        c.execute("INSERT INTO profile_decode_failures VALUES ('/m/q', 'edge', '[1]', 'abc')")
    assert repo.load_decode_failures() == {}


@pytest.mark.parametrize("identity_json", ["not json", '{"a": 1}', "7"])
def test_a_malformed_stored_identity_is_skipped(tmp_path: Path, identity_json: str):
    repo = TrackRepository(tmp_path / "tracks.db")
    repo.record_decode_failure("/m/ok.flac", "edge", IDENT)
    with sqlite3.connect(tmp_path / "tracks.db") as c:
        c.execute("INSERT INTO profile_decode_failures VALUES ('/m/q', 'edge', ?, 1)", (identity_json,))
    assert repo.load_decode_failures() == {"/m/ok.flac": (IDENT, {"edge": 1})}
