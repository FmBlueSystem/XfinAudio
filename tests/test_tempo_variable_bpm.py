"""Variable-tempo tracks are detected, stored and scored apart (S3).

Detection rule: a track is "tempo variable" when its Serato beatgrid
(``SERATO_BEATGRID``) holds more than one marker and its segment tempos spread
more than 2 % (see tests/test_serato_beatgrid_segments.py). Serato also adds
markers for small drifts, so the marker count alone is not the evidence. Mixed In Key's
``BEATGRID`` carries one ``tempo`` only and contributes no marker count.
"""

from __future__ import annotations

import base64
import sqlite3
import struct
from pathlib import Path

import pytest

from xfinaudio.headless.common import _public_track
from xfinaudio.library.models import TrackRecord
from xfinaudio.library.scan_service import scan_folder
from xfinaudio.library.track_repository import SCHEMA_VERSION, TrackRepository
from xfinaudio.recommendation.scoring import TransitionScoringConfig, score_transition


def serato_beatgrid(markers: list[tuple[float, float]], *, newlines: bool = True) -> str:
    """Encode a Serato BeatGrid vorbis value; the last marker carries the BPM."""
    payload = b"\x01\x00" + struct.pack(">I", len(markers))
    for position, beats in markers[:-1]:
        payload += struct.pack(">fI", position, int(beats))
    position, bpm = markers[-1]
    payload += struct.pack(">ff", position, bpm) + b"\x00"
    encoded = base64.b64encode(b"application/octet-stream\x00\x00Serato BeatGrid\x00" + payload).decode()
    encoded = encoded.rstrip("=")  # Serato drops the padding
    return "\n".join(encoded[i : i + 72] for i in range(0, len(encoded), 72)) if newlines else encoded


BASE_TAGS = {"title": ["Grid"], "bpm": ["120.00"], "initialkey": ["8A"], "energylevel": ["6"]}


def scan_one(tags: dict) -> TrackRecord:
    return scan_folder(
        Path("/fixture"),
        list_paths=lambda _: [Path("/fixture/grid.flac")],
        read_tags=lambda _: dict(tags),
        resolve_spectral_profiles=False,
    )[0]


def test_single_marker_serato_grid_is_fixed_tempo() -> None:
    record = scan_one({**BASE_TAGS, "SERATO_BEATGRID": [serato_beatgrid([(0.05, 120.5)])]})

    assert record.tempo_variable is False
    assert record.tempo_marker_count == 1
    assert record.serato_bpm == 120.5


def test_multi_marker_serato_grid_is_variable_tempo() -> None:
    grid = serato_beatgrid([(0.05, 64), (32.1, 128), (95.0, 118.25)])
    record = scan_one({**BASE_TAGS, "SERATO_BEATGRID": [grid]})

    assert record.tempo_variable is True
    assert record.tempo_marker_count == 3
    assert record.serato_bpm == 118.25
    assert "SERATO_BEATGRID" not in record.raw_metadata, "the blob itself is never persisted"


@pytest.mark.parametrize("extra", [{}, {"SERATO_BEATGRID": ["not base64 !!"]}, {"SERATO_BEATGRID": ["AAAA"]}])
def test_missing_or_unreadable_serato_grid_leaves_tempo_unknown(extra: dict) -> None:
    record = scan_one({**BASE_TAGS, **extra})

    assert record.tempo_variable is False
    assert record.tempo_marker_count is None
    assert record.serato_bpm is None
    assert record.bpm == 120.0 and record.metadata_status == "complete"


@pytest.mark.parametrize("tiny", [0.0001, 0.0004999])
def test_tiny_positive_serato_bpm_does_not_abort_the_scan(tiny: float) -> None:
    """A corrupt grid whose BPM rounds to 0.0 reads as no Serato BPM (PR #409 review)."""
    record = scan_one({**BASE_TAGS, "SERATO_BEATGRID": [serato_beatgrid([(0.05, tiny)])]})

    assert record.serato_bpm is None
    assert record.tempo_marker_count == 1 and record.tempo_variable is False
    assert record.bpm == 120.0 and record.metadata_status == "complete"


def test_scan_reads_the_grid_whatever_the_key_case() -> None:
    record = scan_one({**BASE_TAGS, "serato_beatgrid": [serato_beatgrid([(0.0, 4), (9.0, 121.0)], newlines=False)]})

    assert record.tempo_variable is True and record.tempo_marker_count == 2


# --- storage and migration -------------------------------------------------

V7_COLUMNS = """
    path TEXT PRIMARY KEY, title TEXT, artist TEXT, bpm REAL, camelot_key TEXT, energy_level INTEGER,
    energy_in INTEGER, energy_out INTEGER, energy_peak INTEGER, duration REAL, audio_format TEXT,
    audio_codec TEXT, bitrate_kbps REAL, bitrate_mode TEXT, genre TEXT, release_year INTEGER,
    tags_json TEXT NOT NULL DEFAULT '[]',
    metadata_status TEXT NOT NULL CHECK(metadata_status IN ('complete', 'incomplete')),
    missing_required_fields_json TEXT NOT NULL DEFAULT '[]', source_fields_json TEXT NOT NULL DEFAULT '{}',
    raw_metadata_json TEXT NOT NULL DEFAULT '{}', audio_md5 TEXT, spectral_profile_json TEXT,
    danceability_profile_json TEXT, edge_spectral_profile_json TEXT, tonal_profile_json TEXT,
    loudness_profile_json TEXT, file_mtime_ns INTEGER, file_size_bytes INTEGER
"""


def schema_v7_database(parent: Path) -> Path:
    """A database exactly as schema v7 left it, with one complete track."""
    path = parent / "tracks.db"
    with sqlite3.connect(path) as db:
        db.execute(f"CREATE TABLE tracks ({V7_COLUMNS})")
        db.execute(
            "INSERT INTO tracks (path, title, bpm, camelot_key, energy_level, metadata_status) "
            "VALUES ('/music/old.flac', 'Old', 121.0, '8A', 6, 'complete')"
        )
        db.execute("PRAGMA user_version = 7")
    return path


def test_schema_v7_database_gains_tempo_columns_after_a_backup(tmp_path: Path) -> None:
    db_path = schema_v7_database(tmp_path)

    repository = TrackRepository(db_path)

    assert SCHEMA_VERSION == 9
    with sqlite3.connect(db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 9
        columns = {row[1] for row in db.execute("PRAGMA table_info(tracks)")}
    assert {"tempo_variable", "tempo_marker_count", "serato_bpm"} <= columns
    backup = tmp_path / "tracks.db.schema-v7.bak"
    with sqlite3.connect(backup) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert db.execute("SELECT path, bpm FROM tracks").fetchall() == [("/music/old.flac", 121.0)]
    old = repository.list_tracks()[0]
    assert (old.title, old.bpm, old.metadata_status) == ("Old", 121.0, "complete")
    assert (old.tempo_variable, old.tempo_marker_count, old.serato_bpm) == (False, None, None)


def test_tempo_migration_is_idempotent(tmp_path: Path) -> None:
    db_path = schema_v7_database(tmp_path)
    TrackRepository(db_path)
    backups_after_first = sorted(p.name for p in tmp_path.glob("*.bak"))

    reopened = TrackRepository(db_path)

    assert sorted(p.name for p in tmp_path.glob("*.bak")) == backups_after_first
    assert [track.path for track in reopened.list_tracks()] == ["/music/old.flac"]


def test_tempo_fields_round_trip_and_a_rescan_replaces_them(tmp_path: Path) -> None:
    repository = TrackRepository(schema_v7_database(tmp_path))
    variable = TrackRecord(
        path="/music/old.flac",
        title="Old",
        bpm=121.0,
        metadata_status="complete",
        tempo_variable=True,
        tempo_marker_count=4,
        serato_bpm=119.5,
    )
    repository.save_scan_results([variable])

    for stored in (repository.list_tracks()[0], repository.list_display_tracks()[0]):
        assert (stored.tempo_variable, stored.tempo_marker_count, stored.serato_bpm) == (True, 4, 119.5)

    repository.save_scan_results([variable.model_copy(update={"tempo_variable": False, "tempo_marker_count": 1})])
    assert repository.list_tracks()[0].tempo_variable is False


def test_public_track_exposes_the_variable_tempo_flag() -> None:
    fixed = TrackRecord(path="/a.flac", bpm=120.0)
    variable = fixed.model_copy(update={"tempo_variable": True, "tempo_marker_count": 3})

    assert _public_track(fixed)["bpmVariable"] is False
    assert _public_track(variable)["bpmVariable"] is True
    assert "path" not in _public_track(variable)


# --- recommendation --------------------------------------------------------


def track(path: str, bpm: float, key: str, energy: int, *, variable: bool = False) -> TrackRecord:
    return TrackRecord(
        path=path,
        bpm=bpm,
        camelot_key=key,
        energy_level=energy,
        genre="House",
        metadata_status="complete",
        tempo_variable=variable,
        tempo_marker_count=3 if variable else 1,
    )


# Captured from the scorer before variable tempo existed (base 44c5c41):
# (left bpm, right bpm, default fuzzy config?, total, bpm component).
FIXED_TEMPO_GOLDEN = [
    (120.0, 120.0, True, 0.892929, 1.0),
    (120.0, 122.0, True, 0.883065, 0.956597),
    (120.0, 123.5, True, 0.86272, 0.867079),
    (120.0, 125.0, True, 0.831278, 0.728733),
    (120.0, 130.0, True, 0.665657, 0.0),
    (120.0, 240.0, True, 0.892929, 1.0),
    (100.0, 150.0, True, 0.665657, 0.0),
    (128.0, 64.5, True, 0.890762, 0.990463),
    (120.0, 120.0, False, 0.918182, 1.0),
    (120.0, 122.0, False, 0.918182, 1.0),
    (120.0, 123.5, False, 0.861364, 0.75),
    (120.0, 125.0, False, 0.804545, 0.5),
    (120.0, 130.0, False, 0.690909, 0.0),
    (120.0, 240.0, False, 0.918182, 1.0),
    (100.0, 150.0, False, 0.690909, 0.0),
    (128.0, 64.5, False, 0.918182, 1.0),
]


@pytest.mark.parametrize(("left_bpm", "right_bpm", "default", "total", "bpm_score"), FIXED_TEMPO_GOLDEN)
def test_fixed_tempo_pairs_score_exactly_as_before(
    left_bpm: float, right_bpm: float, default: bool, total: float, bpm_score: float
) -> None:
    config = None if default else TransitionScoringConfig()
    score = score_transition(track("/a.flac", left_bpm, "8A", 5), track("/b.flac", right_bpm, "9A", 6), config=config)

    assert score.total_score == total
    assert score.component_scores["bpm"] == bpm_score
    assert score.warnings == []
    assert not any("tempo variable" in text.casefold() for text in score.explanations)


@pytest.mark.parametrize("variable_side", ["left", "right"])
def test_variable_tempo_pair_is_kept_with_a_wider_bpm_tolerance_and_labelled(variable_side: str) -> None:
    left = track("/a.flac", 120.0, "8A", 5, variable=variable_side == "left")
    right = track("/b.flac", 123.5, "9A", 6, variable=variable_side == "right")
    fixed = score_transition(track("/a.flac", 120.0, "8A", 5), track("/b.flac", 123.5, "9A", 6))

    score = score_transition(left, right)

    # 2.92 % apart: a fixed pair loses BPM credit; the variable pair is compared
    # with 2 points of extra tolerance (0.92 %), so it scores like a fixed pair 0.92 % apart.
    close = score_transition(track("/a.flac", 120.0, "8A", 5), track("/b.flac", 121.1, "9A", 6))
    assert fixed.component_scores["bpm"] == 0.867079
    assert score.component_scores["bpm"] == pytest.approx(close.component_scores["bpm"], abs=1e-6)
    assert score.component_scores["bpm"] > 0.98
    assert score.total_score > fixed.total_score
    assert any(text.startswith("Tempo variable") for text in score.warnings)
    assert any(text.startswith("Tempo variable") for text in score.explanations)


def test_variable_tempo_widening_is_bounded() -> None:
    far = score_transition(track("/a.flac", 120.0, "8A", 5, variable=True), track("/b.flac", 135.0, "9A", 6))

    # 12.5 % apart, 10.5 % after the allowance: still past every BPM threshold.
    assert far.component_scores["bpm"] == 0.0
    assert any(text.startswith("Tempo variable") for text in far.warnings)
