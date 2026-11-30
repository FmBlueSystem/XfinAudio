"""Key estimates are stored per track (schema v9), planned as a profile stage and shown (S4)."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from xfinaudio.audio.analyzer import EssentiaKeyAnalyzer
from xfinaudio.audio.key_estimate import CURRENT_KEY_ESTIMATE_VERSION, KeyEstimate, KeyGuess
from xfinaudio.headless import profiles as profiles_module
from xfinaudio.headless.common import _public_track
from xfinaudio.headless.profiles import ProfileCompletion
from xfinaudio.library.models import TrackRecord
from xfinaudio.library.scan_service import ScanCancellationToken
from xfinaudio.library.track_repository import SCHEMA_VERSION, TrackRepository

if TYPE_CHECKING:
    from xfinaudio.headless.backend import HeadlessBackend

V8_COLUMNS = """
    path TEXT PRIMARY KEY, title TEXT, artist TEXT, bpm REAL, camelot_key TEXT, energy_level INTEGER,
    energy_in INTEGER, energy_out INTEGER, energy_peak INTEGER, duration REAL, audio_format TEXT,
    audio_codec TEXT, bitrate_kbps REAL, bitrate_mode TEXT, genre TEXT, release_year INTEGER,
    tags_json TEXT NOT NULL DEFAULT '[]',
    metadata_status TEXT NOT NULL CHECK(metadata_status IN ('complete', 'incomplete')),
    missing_required_fields_json TEXT NOT NULL DEFAULT '[]', source_fields_json TEXT NOT NULL DEFAULT '{}',
    raw_metadata_json TEXT NOT NULL DEFAULT '{}', audio_md5 TEXT, spectral_profile_json TEXT,
    danceability_profile_json TEXT, edge_spectral_profile_json TEXT, tonal_profile_json TEXT,
    loudness_profile_json TEXT, file_mtime_ns INTEGER, file_size_bytes INTEGER,
    tempo_variable INTEGER NOT NULL DEFAULT 0, tempo_marker_count INTEGER, serato_bpm REAL
"""


def schema_v8_database(parent: Path, track_path: str = "/music/old.flac") -> Path:
    """A database exactly as schema v8 left it, with one complete track."""
    path = parent / "tracks.db"
    with sqlite3.connect(path) as db:
        db.execute(f"CREATE TABLE tracks ({V8_COLUMNS})")
        db.execute(
            "INSERT INTO tracks (path, title, bpm, camelot_key, energy_level, metadata_status, tempo_variable) "
            "VALUES (?, 'Old', 121.0, '8A', 6, 'complete', 1)",
            (track_path,),
        )
        db.execute("PRAGMA user_version = 8")
    return path


def guess(edma: str = "9A", bgate: str = "9A") -> KeyEstimate:
    return KeyEstimate(edma=KeyGuess(camelot=edma, strength=0.81), bgate=KeyGuess(camelot=bgate, strength=0.72))


def test_schema_v8_database_gains_the_key_estimate_column_after_a_backup(tmp_path: Path) -> None:
    db_path = schema_v8_database(tmp_path)

    repository = TrackRepository(db_path)

    assert SCHEMA_VERSION == 9
    with sqlite3.connect(db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 9
        columns = {row[1] for row in db.execute("PRAGMA table_info(tracks)")}
    assert "key_estimate_json" in columns
    backup = tmp_path / "tracks.db.schema-v8.bak"
    with sqlite3.connect(backup) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
        assert db.execute("SELECT path, camelot_key FROM tracks").fetchall() == [("/music/old.flac", "8A")]
    old = repository.list_tracks()[0]
    assert (old.title, old.camelot_key, old.tempo_variable, old.metadata_status) == ("Old", "8A", True, "complete")
    assert old.key_estimate is None


def test_key_estimate_migration_is_idempotent(tmp_path: Path) -> None:
    db_path = schema_v8_database(tmp_path)
    TrackRepository(db_path)
    backups = sorted(p.name for p in tmp_path.glob("*.bak"))

    reopened = TrackRepository(db_path)

    assert sorted(p.name for p in tmp_path.glob("*.bak")) == backups
    assert [track.path for track in reopened.list_tracks()] == ["/music/old.flac"]


def test_key_estimate_round_trips_with_its_file_identity_and_survives_a_rescan(tmp_path: Path) -> None:
    audio = tmp_path / "old.flac"
    audio.write_bytes(b"fLaC")
    repository = TrackRepository(schema_v8_database(tmp_path, str(audio)))
    stat = audio.stat()

    assert repository.update_key_estimate(str(audio), guess(), expected_file_identity=(stat.st_mtime_ns, stat.st_size))

    for stored in (repository.list_tracks()[0], repository.list_display_tracks()[0]):
        assert stored.key_estimate is not None
        assert (stored.key_estimate.edma.camelot, stored.key_estimate.edma.strength) == ("9A", 0.81)
        assert (stored.key_estimate.bgate.camelot, stored.key_estimate.bgate.strength) == ("9A", 0.72)
        assert stored.key_estimate.analyzer == "essentia 2.1-beta6-dev KeyExtractor"
    cache = repository.load_key_estimate_cache([str(audio)])
    assert cache[str(audio)][:2] == (stat.st_mtime_ns, stat.st_size)

    repository.save_scan_results([repository.list_tracks()[0].model_copy(update={"key_estimate": None})])
    assert repository.list_tracks()[0].key_estimate is not None, "a rescan keeps the audio-derived estimate"


def test_a_stale_file_identity_is_refused(tmp_path: Path) -> None:
    audio = tmp_path / "old.flac"
    audio.write_bytes(b"fLaC")
    repository = TrackRepository(schema_v8_database(tmp_path, str(audio)))

    assert repository.update_key_estimate(str(audio), guess(), expected_file_identity=(1, 1)) is False
    assert repository.list_tracks()[0].key_estimate is None


# --- planning ---------------------------------------------------------------


def test_the_key_stage_is_planned_after_the_existing_stages() -> None:
    assert [stage for stage, *_ in profiles_module.STAGES] == ["spectral", "danceability", "edge", "key"]
    assert profiles_module.STAGES[-1][1:] == ("key_estimate", CURRENT_KEY_ESTIMATE_VERSION, EssentiaKeyAnalyzer)


class _Repository:
    def __init__(self, records: list[SimpleNamespace]) -> None:
        self.records = records

    def update_key_estimate(self, path: str, profile: object, *, expected_file_identity: object) -> bool:
        for record in self.records:
            if record.path == path:
                record.key_estimate = profile
                return True
        return False

    # The decode-failure marker store; these tests keep nothing across instances.
    def load_decode_failures(self) -> dict[str, Any]:
        return {}

    def record_decode_failure(self, path: str, stage: str, identity: tuple[object, ...]) -> int:
        return 0

    def clear_decode_failure(self, path: str, stage: str) -> None:
        pass


class _Sink:
    def invalidate(self) -> None:
        pass


class _Backend:
    def __init__(self, records: list[SimpleNamespace], root: Path) -> None:
        self.records = records
        self.roots = [root]
        self.repository = _Repository(records)
        self.editor = self.live = self.loudness = _Sink()
        self.preferences = SimpleNamespace()

    def _records(self) -> list[SimpleNamespace]:
        return list(self.records)

    def _library(self) -> dict[str, Any]:
        return {"tracks": []}

    def invalidate_review(self) -> None:
        pass

    def invalidate_optional_ai(self) -> None:
        pass


def test_status_counts_the_key_stage_and_the_job_runs_it_one_track_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    done = SimpleNamespace(analysis_version=1)
    records = []
    for index in range(4):
        path = root / f"{index}.flac"
        path.write_bytes(b"fLaC")
        records.append(
            SimpleNamespace(
                path=str(path),
                duration=300.0,
                spectral_profile=done,
                danceability_profile=done,
                edge_spectral_profile=done,
                key_estimate=done if index == 0 else None,
            )
        )
    lock = threading.Lock()
    active = peak = 0

    class KeyAnalyzer:
        def analyze(self, path: Path) -> SimpleNamespace:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            threading.Event().wait(0.01)
            with lock:
                active -= 1
            return SimpleNamespace(analysis_version=1)

    stages = (*profiles_module.STAGES[:3], ("key", "key_estimate", 1, KeyAnalyzer))
    monkeypatch.setattr(profiles_module, "STAGES", stages)
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    # The fake KeyAnalyzer replaces essentia, so the key probe must not depend on it being installed.
    monkeypatch.setattr(profiles_module, "key_dependencies_available", lambda: True)
    completion = ProfileCompletion(cast("HeadlessBackend", _Backend(records, root)))
    completion.max_workers = 2

    status = completion.status()
    assert (status["keyReadyCount"], status["keyPendingCount"]) == (1, 3)
    assert (status["readyCount"], status["pendingCount"]) == (1, 3)

    progress: list[dict[str, Any]] = []
    result = completion.execute("profiles.complete", {}, ScanCancellationToken(), progress.append)

    assert peak == 1, "essentia decodes a whole file: the key stage never runs two at once"
    assert {event["stage"] for event in progress} == {"spectral", "danceability", "edge", "key"}
    assert result["status"]["keyPendingCount"] == 0
    assert result["status"]["state"] == "complete"


# --- display ----------------------------------------------------------------


def test_public_track_exposes_the_doubt_and_both_estimates() -> None:
    base = TrackRecord(path="/m/a.flac", camelot_key="8A", metadata_status="complete")

    unanalysed = _public_track(base)
    assert (unanalysed["keyDoubtful"], unanalysed["keyEstimate"]) == (False, None)

    agreeing = _public_track(base.model_copy(update={"key_estimate": guess("8A", "9A")}))
    assert agreeing["keyDoubtful"] is False
    assert agreeing["keyEstimate"] == {"edma": "8A", "bgate": "9A"}

    doubtful = _public_track(base.model_copy(update={"key_estimate": guess("9A", "10B")}))
    assert doubtful["keyDoubtful"] is True
    assert doubtful["keyEstimate"] == {"edma": "9A", "bgate": "10B"}
