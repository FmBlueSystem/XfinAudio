"""Profiles status: pending counts per analysis and a measured remaining time (S2)."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from xfinaudio.headless import profiles as profiles_module
from xfinaudio.headless.profiles import ProfileCompletion
from xfinaudio.library.scan_service import ScanCancellationToken
from xfinaudio.library.track_repository import SCHEMA_VERSION, TrackRepository

if TYPE_CHECKING:
    from xfinaudio.headless.backend import HeadlessBackend

# Any positive version stamps the fake profiles; the stage tuple supplies the expected one.
VERSION = 1


class _Clock:
    """A deterministic monotonic clock the analyzers advance per decoded track."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seconds = 0.0

    def now(self) -> float:
        with self._lock:
            return self._seconds

    def advance(self, seconds: float) -> None:
        with self._lock:
            self._seconds += seconds


class _Sink:
    """Stands in for the derived contexts the completion retires."""

    def __init__(self) -> None:
        self.invalidations = 0

    def invalidate(self) -> None:
        self.invalidations += 1


class _Repository:
    """Persists a fake profile by writing the same field the library reader would store."""

    def __init__(self, records: list[SimpleNamespace], store: TrackRepository | None = None) -> None:
        self.records = records
        self.saved: list[tuple[str, str]] = []
        # The decode-failure marker lives in a real tracks.db when a test passes one.
        self.store = store

    def load_decode_failures(self) -> dict[str, tuple[tuple[object, ...], dict[str, int]]]:
        return self.store.load_decode_failures() if self.store is not None else {}

    def record_decode_failure(self, path: str, stage: str, identity: tuple[object, ...]) -> int:
        return self.store.record_decode_failure(path, stage, identity) if self.store is not None else 0

    def clear_decode_failure(self, path: str, stage: str) -> None:
        if self.store is not None:
            self.store.clear_decode_failure(path, stage)

    def _save(self, field: str, path: str, profile: object) -> bool:
        for record in self.records:
            if record.path == path:
                setattr(record, field, profile)
                self.saved.append((field, path))
                return True
        return False

    def update_spectral_profile(self, path: str, profile: object, *, expected_file_identity: object) -> bool:
        assert expected_file_identity is not None
        return self._save("spectral_profile", path, profile)

    def update_danceability_profile(self, path: str, profile: object, *, expected_file_identity: object) -> bool:
        assert expected_file_identity is not None
        return self._save("danceability_profile", path, profile)

    def update_edge_spectral_profile(self, path: str, profile: object, *, expected_file_identity: object) -> bool:
        assert expected_file_identity is not None
        return self._save("edge_spectral_profile", path, profile)


class _Backend:
    """The narrow surface ``ProfileCompletion`` reads from the headless backend."""

    def __init__(self, records: list[SimpleNamespace], root: Path, store: TrackRepository | None = None) -> None:
        self.records = records
        self.roots = [root]
        self.repository = _Repository(records, store)
        self.editor = _Sink()
        self.live = _Sink()
        self.loudness = _Sink()
        self.preferences = SimpleNamespace(get_profiles=lambda: {}, update_profiles=lambda params: params)

    def _records(self) -> list[SimpleNamespace]:
        return list(self.records)

    def _library(self) -> dict[str, Any]:
        return {"tracks": [], "count": len(self.records)}

    def invalidate_review(self) -> None:
        pass

    def invalidate_optional_ai(self) -> None:
        pass


def _record(path: Path, duration: float | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        path=str(path),
        duration=duration,
        spectral_profile=None,
        danceability_profile=None,
        edge_spectral_profile=None,
        key_estimate=None,
    )


def _analyzer(clock: _Clock, *, cancel: ScanCancellationToken | None = None) -> type:
    """A zero-argument adapter whose analysis costs a deterministic two seconds."""

    class Analyzer:
        def analyze(self, path: Path) -> SimpleNamespace:
            clock.advance(2.0)
            if cancel is not None:
                cancel.cancel()
            return SimpleNamespace(analysis_version=VERSION, source=str(path))

    return Analyzer


def _stages(clock: _Clock, cancel: ScanCancellationToken | None = None) -> tuple:
    return (
        ("spectral", "spectral_profile", VERSION, _analyzer(clock)),
        ("danceability", "danceability_profile", VERSION, _analyzer(clock, cancel=cancel)),
        ("edge", "edge_spectral_profile", VERSION, _analyzer(clock)),
    )


def _library(tmp_path: Path, count: int) -> tuple[Path, list[SimpleNamespace]]:
    root = tmp_path.resolve()
    records = []
    for index in range(count):
        path = root / f"{index}.flac"
        path.write_bytes(b"fLaC")
        records.append(_record(path))
    return root, records


def _completion(backend: _Backend) -> ProfileCompletion:
    """The orchestration only reads the narrow backend surface this test stands in for."""
    return ProfileCompletion(cast("HeadlessBackend", backend))


def test_status_reports_pending_counts_per_analysis_and_keeps_the_summary_fields(tmp_path: Path) -> None:
    root, records = _library(tmp_path, 4)
    stored = SimpleNamespace(analysis_version=VERSION)
    for record in records:
        record.spectral_profile = stored
    records[0].danceability_profile = stored
    status = _completion(_Backend(records, root)).status()

    assert status["spectralReadyCount"] == 4
    assert status["spectralPendingCount"] == 0
    assert status["danceabilityReadyCount"] == 1
    assert status["danceabilityPendingCount"] == 3
    assert status["edgeReadyCount"] == 0
    assert status["edgePendingCount"] == 4
    # The summary fields that already shipped keep their meaning.
    assert status["state"] == "idle"
    assert status["totalTracks"] == 4
    assert status["readyCount"] == 0
    assert status["pendingCount"] == 4
    assert status["failedCount"] == 0
    # Nothing has been measured yet, so no remaining time is invented.
    assert status["estimatedRemainingSeconds"] is None


def test_short_tracks_are_not_applicable_for_edges_and_never_queued(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    short = root / "short.flac"
    long = root / "long.flac"
    short.write_bytes(b"fLaC")
    long.write_bytes(b"fLaC")
    stored = SimpleNamespace(analysis_version=VERSION)
    records = [_record(short, duration=40.0), _record(long, duration=300.0)]
    records[0].spectral_profile = stored
    records[0].danceability_profile = stored
    records[0].key_estimate = stored
    backend = _Backend(records, root)
    completion = _completion(backend)

    status = completion.status()

    # Under the edge minimum the edge stage does not apply: not pending, not failed.
    assert status["edgeNotApplicableCount"] == 1
    assert status["edgePendingCount"] == 1
    assert status["edgeReadyCount"] == 0
    assert status["failedCount"] == 0
    # Spectral + danceability make the short track complete even without an edge profile.
    assert status["readyCount"] == 1
    assert status["pendingCount"] == 1

    analysed: list[tuple[str, str]] = []

    def analyzer(stage: str) -> type:
        class RecordingAnalyzer:
            def analyze(self, path: Path) -> SimpleNamespace:
                analysed.append((stage, Path(path).name))
                return SimpleNamespace(analysis_version=VERSION)

        return RecordingAnalyzer

    monkeypatch.setattr(
        profiles_module,
        "STAGES",
        (
            ("spectral", "spectral_profile", VERSION, analyzer("spectral")),
            ("danceability", "danceability_profile", VERSION, analyzer("danceability")),
            ("edge", "edge_spectral_profile", VERSION, analyzer("edge")),
        ),
    )
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    progress: list[dict[str, Any]] = []

    result = completion.execute("profiles.complete", {}, ScanCancellationToken(), progress.append)

    # Retrying never queues the short track for the edge stage either.
    assert [name for stage, name in analysed if stage == "edge"] == ["long.flac"]
    assert {event["totalCount"] for event in progress if event["stage"] == "edge"} == {1}
    assert records[0].edge_spectral_profile is None
    final = result["status"]
    assert result["cancelled"] is False
    assert final["state"] == "complete"
    assert final["edgePendingCount"] == 0
    assert final["edgeNotApplicableCount"] == 1
    assert final["failedCount"] == 0


def test_unknown_duration_keeps_the_edge_stage_pending(tmp_path: Path) -> None:
    root, records = _library(tmp_path, 1)

    status = _completion(_Backend(records, root)).status()

    # Without a stored duration there is no evidence the track is short, so nothing changes.
    assert status["edgeNotApplicableCount"] == 0
    assert status["edgePendingCount"] == 1


def test_status_estimates_the_remaining_time_from_measured_per_track_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, records = _library(tmp_path, 2)
    clock = _Clock()
    token = ScanCancellationToken()
    monkeypatch.setattr(profiles_module, "STAGES", _stages(clock, token))
    monkeypatch.setattr(profiles_module, "_clock", clock.now)
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    completion = _completion(_Backend(records, root))
    assert completion.status()["estimatedRemainingSeconds"] is None

    progress: list[dict[str, Any]] = []
    result = completion.execute("profiles.complete", {}, token, progress.append)

    status = result["status"]
    assert result["cancelled"] is True
    # The spectral pass measured two decoded tracks at two seconds each.
    assert status["spectralPendingCount"] == 0
    assert status["danceabilityPendingCount"] == 2
    assert status["edgePendingCount"] == 2
    assert status["estimatedRemainingSeconds"] == 8
    assert progress[0]["estimatedRemainingSeconds"] is None
    started = [event for event in progress if event["stage"] == "danceability" and event["processedCount"] == 0]
    assert started
    assert started[0]["estimatedRemainingSeconds"] == 8


def _failing_edge_stages(bad: str) -> tuple:
    """Every stage succeeds except the edge stage on ``bad``, which yields no profile, as a damaged FLAC does."""

    def analyzer(stage: str) -> type:
        class Analyzer:
            def analyze(self, path: Path) -> SimpleNamespace | None:
                if stage == "edge" and Path(path).name == bad:
                    return None
                return SimpleNamespace(analysis_version=VERSION)

        return Analyzer

    return (
        ("spectral", "spectral_profile", VERSION, analyzer("spectral")),
        ("danceability", "danceability_profile", VERSION, analyzer("danceability")),
        ("edge", "edge_spectral_profile", VERSION, analyzer("edge")),
    )


def test_a_track_that_fails_the_same_stage_in_two_runs_is_unanalyzable_not_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, records = _library(tmp_path, 2)
    monkeypatch.setattr(profiles_module, "STAGES", _failing_edge_stages("1.flac"))
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    completion = _completion(_Backend(records, root))
    assert completion.status()["unanalyzableCount"] == 0

    first = completion.execute("profiles.complete", {}, ScanCancellationToken(), lambda event: None)["status"]
    # One failed run can be a passing problem, so the track is still pending.
    assert (first["readyCount"], first["pendingCount"], first["unanalyzableCount"], first["failedCount"]) == (
        1,
        1,
        0,
        1,
    )

    second = completion.execute("profiles.complete", {}, ScanCancellationToken(), lambda event: None)["status"]
    assert (second["readyCount"], second["pendingCount"], second["unanalyzableCount"]) == (1, 0, 1)
    assert second["failedCount"] == 1
    # The per-analysis counts still show the missing edge profile.
    assert second["edgePendingCount"] == 1
    assert second["totalTracks"] == second["readyCount"] + second["pendingCount"] + second["unanalyzableCount"]
    assert second["state"] == "partial"
    # A rescan rebuilds derived contexts but does not forget a file that is still the same file.
    completion.invalidate()
    assert completion.status()["unanalyzableCount"] == 1


def test_a_replaced_file_is_pending_again_and_a_missing_file_never_counts_as_unanalyzable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, records = _library(tmp_path, 2)
    monkeypatch.setattr(profiles_module, "STAGES", _failing_edge_stages("1.flac"))
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    completion = _completion(_Backend(records, root))
    for _ in range(2):
        completion.execute("profiles.complete", {}, ScanCancellationToken(), lambda event: None)
    assert completion.status()["unanalyzableCount"] == 1

    (root / "1.flac").write_bytes(b"fLaC-re-encoded")
    status = completion.status()
    assert (status["pendingCount"], status["unanalyzableCount"]) == (1, 0)

    # A file that cannot be reached (an unplugged volume) is not evidence of a damaged file.
    (tmp_path / "gone").mkdir()
    gone_root, gone_records = _library(tmp_path / "gone", 1)
    gone = _completion(_Backend(gone_records, gone_root))
    (gone_root / "0.flac").unlink()
    for _ in range(2):
        gone.execute("profiles.complete", {}, ScanCancellationToken(), lambda event: None)
    assert (gone.status()["pendingCount"], gone.status()["unanalyzableCount"]) == (1, 0)


def _counting_edge_stages(bad: str | None, decodes: list[str]) -> tuple:
    """Like :func:`_failing_edge_stages`, and it records every edge decode it is asked for."""

    def analyzer(stage: str) -> type:
        class Analyzer:
            def analyze(self, path: Path) -> SimpleNamespace | None:
                if stage == "edge":
                    decodes.append(Path(path).name)
                    if Path(path).name == bad:
                        return None
                return SimpleNamespace(analysis_version=VERSION)

        return Analyzer

    return (
        ("spectral", "spectral_profile", VERSION, analyzer("spectral")),
        ("danceability", "danceability_profile", VERSION, analyzer("danceability")),
        ("edge", "edge_spectral_profile", VERSION, analyzer("edge")),
    )


def _run(completion: ProfileCompletion) -> dict[str, Any]:
    return completion.execute("profiles.complete", {}, ScanCancellationToken(), lambda event: None)["status"]


def _stored_runs(db_path: Path) -> list[tuple[str, str, int]]:
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute("SELECT path, stage, failed_runs FROM profile_decode_failures ORDER BY path, stage")
        return [(Path(path).name, stage, runs) for path, stage, runs in rows]


def _restarted(records: list[SimpleNamespace], root: Path, db_path: Path) -> ProfileCompletion:
    """A new backend and service on the same tracks.db, as after an app restart."""
    return _completion(_Backend(records, root, TrackRepository(db_path)))


def test_the_unanalyzable_marker_survives_a_restart_and_the_track_is_still_retried_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    music = tmp_path / "music"
    music.mkdir()
    root, records = _library(music, 2)
    db_path = tmp_path / "data" / "tracks.db"
    decodes: list[str] = []
    monkeypatch.setattr(profiles_module, "STAGES", _counting_edge_stages("1.flac", decodes))
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    first = _restarted(records, root, db_path)
    _run(first)
    before = _run(first)
    assert (before["pendingCount"], before["unanalyzableCount"]) == (0, 1)

    restarted = _restarted(records, root, db_path)
    status = restarted.status()
    # Right after the restart, with no run, the damaged file is still «no se puede analizar».
    assert (status["readyCount"], status["pendingCount"], status["unanalyzableCount"]) == (1, 0, 1)
    assert status["totalTracks"] == status["readyCount"] + status["pendingCount"] + status["unanalyzableCount"]

    decodes.clear()
    after = _run(restarted)
    # «Completar / reintentar perfiles» still retries it with exactly one decode, and the count holds.
    assert decodes == ["1.flac"]
    assert (after["pendingCount"], after["unanalyzableCount"]) == (0, 1)
    assert _stored_runs(db_path) == [("1.flac", "edge", 3)]


def test_a_changed_file_identity_starts_the_stored_count_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    music = tmp_path / "music"
    music.mkdir()
    root, records = _library(music, 2)
    db_path = tmp_path / "data" / "tracks.db"
    monkeypatch.setattr(profiles_module, "STAGES", _counting_edge_stages("1.flac", []))
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    first = _restarted(records, root, db_path)
    for _ in range(2):
        _run(first)
    assert _stored_runs(db_path) == [("1.flac", "edge", 2)]

    (root / "1.flac").write_bytes(b"fLaC-re-encoded")
    restarted = _restarted(records, root, db_path)
    status = restarted.status()
    assert (status["pendingCount"], status["unanalyzableCount"]) == (1, 0)
    # One failed run of the new file is a first failure, not the third.
    after = _run(restarted)
    assert (after["pendingCount"], after["unanalyzableCount"]) == (1, 0)
    assert _stored_runs(db_path) == [("1.flac", "edge", 1)]


def test_a_successful_retry_clears_the_stored_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    music = tmp_path / "music"
    music.mkdir()
    root, records = _library(music, 2)
    db_path = tmp_path / "data" / "tracks.db"
    monkeypatch.setattr(profiles_module, "STAGES", _counting_edge_stages("1.flac", []))
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    first = _restarted(records, root, db_path)
    for _ in range(2):
        _run(first)

    # The decoder now reads the file (a fixed codec): the retry finds the edge profile.
    monkeypatch.setattr(profiles_module, "STAGES", _counting_edge_stages(None, []))
    retried = _run(_restarted(records, root, db_path))
    assert (retried["readyCount"], retried["pendingCount"], retried["unanalyzableCount"]) == (2, 0, 0)
    assert _stored_runs(db_path) == []
    assert _restarted(records, root, db_path).status()["unanalyzableCount"] == 0


def _decode_failure_table(db_path: Path) -> bool:
    with sqlite3.connect(db_path) as connection:
        found = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'profile_decode_failures'"
        ).fetchone()
    return found is not None


def test_the_marker_table_migration_runs_on_an_old_and_on_an_already_migrated_database(tmp_path: Path) -> None:
    db_path = tmp_path / "tracks.db"
    TrackRepository(db_path)
    # A database the previous release wrote: same schema version, no marker table, one track.
    with sqlite3.connect(db_path) as connection:
        connection.execute("DROP TABLE profile_decode_failures")
        connection.execute("INSERT INTO tracks (path, metadata_status) VALUES ('/music/a.flac', 'complete')")
    assert not _decode_failure_table(db_path)

    migrated = TrackRepository(db_path)
    assert _decode_failure_table(db_path)
    assert migrated.load_decode_failures() == {}
    assert [record.path for record in migrated.list_tracks()] == ["/music/a.flac"]
    migrated.record_decode_failure("/music/a.flac", "edge", ((1, 2), 3, 4, 5, 6, 7))

    again = TrackRepository(db_path)
    # Opening an already-migrated database keeps the stored marker and the schema version.
    assert again.load_decode_failures() == {"/music/a.flac": (((1, 2), 3, 4, 5, 6, 7), {"edge": 1})}
    assert [record.path for record in again.list_tracks()] == ["/music/a.flac"]
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    # An additive table needs no version bump, so no pre-migration copy is written.
    assert list(tmp_path.glob("*.bak")) == []


def test_a_malformed_stored_marker_row_never_stops_the_backend_from_starting(tmp_path: Path) -> None:
    from xfinaudio.headless.backend import HeadlessBackend

    data = tmp_path / "data"
    data.mkdir()
    music = tmp_path / "music"
    music.mkdir()
    track = music / "a.flac"
    track.write_bytes(b"fLaC")
    repository = TrackRepository(data / "tracks.db")
    repository.record_decode_failure("/m/ok.flac", "edge", ((1, 2), 3, 4, 5, 6, 7))
    with sqlite3.connect(data / "tracks.db") as connection:
        connection.execute("INSERT INTO tracks (path, metadata_status) VALUES (?, 'complete')", (str(track),))
        # A non-integer run count for a real library track: unreadable, so it must be skipped.
        connection.execute(
            "INSERT INTO profile_decode_failures VALUES (?, 'edge', '[[1, 2], 3, 4, 5, 6, 7]', 'abc')", (str(track),)
        )

    backend = HeadlessBackend(data)

    # Only the readable row is loaded; the malformed one is skipped instead of failing startup.
    assert backend.profiles.decode_failures == {"/m/ok.flac": (((1, 2), 3, 4, 5, 6, 7), {"edge": 1})}
    assert backend.profiles.status()["unanalyzableCount"] == 0
