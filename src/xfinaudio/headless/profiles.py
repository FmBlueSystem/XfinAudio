"""Qt-neutral, read-only orchestration of the three original profile analyzers."""

from __future__ import annotations

import importlib
import logging
import math
import os
import sqlite3
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

from xfinaudio.audio.analyzer import (
    EssentiaKeyAnalyzer,
    LibrosaDanceabilityAnalyzer,
    LibrosaEdgeSpectralAnalyzer,
    LibrosaSpectralAnalyzer,
)
from xfinaudio.audio.danceability import CURRENT_DANCEABILITY_VERSION
from xfinaudio.audio.key_estimate import CURRENT_KEY_ESTIMATE_VERSION
from xfinaudio.audio.spectral_profile import (
    CURRENT_ANALYSIS_VERSION,
    CURRENT_EDGE_ANALYSIS_VERSION,
    edge_profile_not_applicable,
)
from xfinaudio.headless.common import BackendError, _inside
from xfinaudio.headless.serato_safety import source_identity
from xfinaudio.library.models import TrackRecord
from xfinaudio.library.scan_service import ScanCancellationToken, read_mutagen_tags
from xfinaudio.library.track_repository import TrackRepository

if TYPE_CHECKING:
    from xfinaudio.headless.backend import HeadlessBackend

LOGGER = logging.getLogger(__name__)
PROFILE_FIELDS = {
    "profiles.status": set(),
    "profiles.complete": set(),
    "profiles.settings.get": set(),
    "profiles.settings.update": {"revision", "spectralCohesion"},
}
STAGES = (
    ("spectral", "spectral_profile", CURRENT_ANALYSIS_VERSION, LibrosaSpectralAnalyzer),
    ("danceability", "danceability_profile", CURRENT_DANCEABILITY_VERSION, LibrosaDanceabilityAnalyzer),
    ("edge", "edge_spectral_profile", CURRENT_EDGE_ANALYSIS_VERSION, LibrosaEdgeSpectralAnalyzer),
    # Second-opinion key (essentia edma + bgate) for the «Tonalidad dudosa» warning.
    ("key", "key_estimate", CURRENT_KEY_ESTIMATE_VERSION, EssentiaKeyAnalyzer),
)
# essentia decodes the whole file (~1.06 s per track), so its stage runs one track at a time.
SERIAL_STAGES = frozenset({"key"})
# A tag write keeps the recording's duration; this is the tolerance the library allows.
MAX_TAG_WRITE_DURATION_DELTA = 2.0
# A track is «no se puede analizar» once the same stage found no profile for the same
# file in this many completion runs. One failed run can be a passing problem; a damaged
# file (the edge stage's «Edge spectral analysis failed ... MacError») fails every run.
UNANALYZABLE_AFTER_RUNS = 2


def _clock() -> float:
    """Monotonic seconds; one indirection so the remaining-time estimate stays testable."""
    return time.monotonic()


def dependencies_available() -> bool:
    """Probe lazy librosa modules only when requested work actually needs them.

    These back the spectral, danceability and edge stages. essentia is probed apart
    (:func:`key_dependencies_available`) so a missing essentia skips only the key stage.
    """
    try:
        for module in (
            "librosa.core.audio",
            "librosa.feature.spectral",
            "librosa.onset",
            "librosa.decompose",
        ):
            importlib.import_module(module)
        return True
    except Exception:
        LOGGER.exception("Original profile dependencies are unavailable")
        return False


def key_dependencies_available() -> bool:
    """Whether essentia, which only the advisory key stage needs, can be imported."""
    try:
        importlib.import_module("essentia.standard")
        return True
    except Exception:
        LOGGER.warning("essentia is unavailable; the key stage is skipped", exc_info=True)
        return False


def _identity(path: Path, roots: list[Path]) -> tuple[object, ...] | None:
    try:
        if any(_inside(path, root) for root in roots):
            return source_identity(path)
    except (OSError, RuntimeError):
        pass
    return None


def same_recording(record: TrackRecord, path: Path) -> bool:
    """Whether the library's own reader still finds the same recording at ``path``."""
    expected = record.duration
    if expected is None:
        return False
    try:
        tags = read_mutagen_tags(path)
    except Exception:
        # A missing, moved or unreadable file fails closed, exactly as before.
        return False
    if tags is None:
        return False
    duration = tags.get("__duration__")
    return (
        isinstance(duration, (int, float))
        and not isinstance(duration, bool)
        and math.isfinite(duration)
        and abs(duration - expected) <= MAX_TAG_WRITE_DURATION_DELTA
    )


def _needs_stage(record: TrackRecord, stage: str, field: str) -> bool:
    """Whether ``record`` still owes work to ``stage``.

    The edge stage skips tracks under the edge minimum: the duration the scan
    already stored decides, so a short track is never queued, retried or
    counted as failed for edges, and never needs another decode to say so.
    """
    if getattr(record, field) is not None:
        return False
    return not (stage == "edge" and edge_profile_not_applicable(record.duration))


def current_records(
    repository: TrackRepository,
    records: list[TrackRecord],
    roots: list[Path],
    *,
    checked: frozenset[str] | None = None,
) -> list[TrackRecord]:
    """Reject stale versions/identities for both display counts and domain consumers.

    ``checked`` names the tracks whose on-disk identity this caller acts on: only those
    are read from disk, and every other record keeps the profile the scan stored, so a
    caller that edits part of the library does not re-check the rest of it. A tag-only
    rewrite keeps the remembered profiles: the audio reader confirms the recording is
    the same one the library scanned (S20, S5).
    """
    paths = [record.path for record in records]
    caches = {field: getattr(repository, f"load_{field}_cache")(paths) for _, field, _, _ in STAGES}
    result = []
    for record in records:
        on_disk = checked is None or record.path in checked
        identity = _identity(Path(record.path), roots) if on_disk else None
        healed = False
        if identity is not None:
            for _, field, _, _ in STAGES:
                entry = caches[field].get(record.path)
                if entry is not None and (entry[0], entry[1]) != (identity[4], identity[3]):
                    healed = same_recording(record, Path(record.path))
                    break
        updates = {}
        for _, field, version, _ in STAGES:
            entry = caches[field].get(record.path)
            # Original cache contract: mtime_ns, size_bytes, profile. Identity's
            # lineage and regular-file checks additionally reject path escapes.
            valid = entry is not None and (
                identity is not None and ((entry[0], entry[1]) == (identity[4], identity[3]) or healed)
                if on_disk
                else True
            )
            updates[field] = entry[2] if valid and entry is not None and entry[2].analysis_version == version else None
        result.append(record.model_copy(update=updates))
    return result


class ProfileCompletion:
    """The server owns the single job; only at most two files are in flight."""

    def __init__(self, backend: HeadlessBackend) -> None:
        self.backend = backend
        self.failed: set[str] = set()
        self.state = "idle"
        self.max_workers = max(1, min(2, (os.cpu_count() or 2) - 1))
        self._commit_lock = threading.RLock()
        self._measurement_lock = threading.RLock()
        # Seconds of decoding measured per stage; a run fills it as it commits tracks.
        self.stage_seconds: dict[str, float] = {}
        # essentia availability, probed once and re-probed after every invalidation.
        self._key_available: bool | None = None
        # path -> (file identity, {stage: runs in which that stage found no profile}).
        # Only a reachable file counts, and invalidate() keeps it: a rescan does not
        # repair a damaged file, while a changed identity starts the count again.
        # It is loaded from and written through to the app-owned tracks.db, so the
        # marker survives a restart.
        self.decode_failures: dict[str, tuple[tuple[object, ...], dict[str, int]]] = self._load_decode_failures()

    def invalidate(self) -> None:
        self.failed.clear()
        self.state = "idle"
        self._key_available = None
        with self._measurement_lock:
            self.stage_seconds.clear()

    def key_available(self) -> bool:
        if self._key_available is None:
            self._key_available = key_dependencies_available()
        return self._key_available

    def _active_stages(self) -> tuple[tuple[str, str, int, Any], ...]:
        """The stages this process can run: the key stage only when essentia imports."""
        if any(stage == "key" for stage, *_ in STAGES) and not self.key_available():
            return tuple(entry for entry in STAGES if entry[0] != "key")
        return STAGES

    def _estimate_remaining(self, pending: dict[str, int]) -> int | None:
        """Seconds left, from the per-track time this process measured and the pending work."""
        if not any(pending.values()):
            return 0
        with self._measurement_lock:
            measured = dict(self.stage_seconds)
        known = [seconds for seconds in measured.values() if seconds > 0]
        if not known:
            return None
        # A stage that has not run yet is estimated with the average already measured.
        fallback = sum(known) / len(known)
        total = sum(count * measured.get(stage, fallback) for stage, count in pending.items() if count)
        return math.ceil(total)

    def _load_decode_failures(self) -> dict[str, tuple[tuple[object, ...], dict[str, int]]]:
        try:
            return self.backend.repository.load_decode_failures()
        except sqlite3.Error:
            LOGGER.exception("Could not read the stored profile decode failures")
            return {}

    def _note_failure(self, path: str, stage: str, identity: tuple[object, ...]) -> None:
        known, stages = self.decode_failures.get(path, (identity, {}))
        if known != identity:
            stages = {}
        self.decode_failures[path] = (identity, {**stages, stage: stages.get(stage, 0) + 1})
        try:
            self.backend.repository.record_decode_failure(path, stage, identity)
        except sqlite3.Error:
            # The in-memory count still holds for this process; only the restart memory is lost.
            LOGGER.exception("Could not store the profile decode failure of %s", path)

    def _clear_failure(self, path: str, stage: str) -> None:
        known, failed_stages = self.decode_failures[path]
        self.decode_failures[path] = (known, {k: v for k, v in failed_stages.items() if k != stage})
        try:
            self.backend.repository.clear_decode_failure(path, stage)
        except sqlite3.Error:
            LOGGER.exception("Could not clear the stored profile decode failure of %s", path)

    def _unanalyzable(self, records: list[TrackRecord], ready: set[str]) -> set[str]:
        """Not-ready tracks whose remaining stage keeps failing on the very same file."""
        found = set()
        for record in records:
            entry = self.decode_failures.get(record.path)
            if record.path in ready or entry is None:
                continue
            identity, stages = entry
            if (
                any(
                    stages.get(stage, 0) >= UNANALYZABLE_AFTER_RUNS and _needs_stage(record, stage, field)
                    for stage, field, _, _ in STAGES
                )
                and _identity(Path(record.path), self.backend.roots) == identity
            ):
                found.add(record.path)
        return found

    def _measure(self, stage: str, analyzed: int, started: float) -> None:
        if analyzed <= 0:
            return
        with self._measurement_lock:
            self.stage_seconds[stage] = max(0.0, _clock() - started) / analyzed

    def status(self) -> dict[str, Any]:
        records = self.backend._records()
        counts = {stage: sum(getattr(record, field) is not None for record in records) for stage, field, _, _ in STAGES}
        # Tracks whose stored duration is under the edge minimum have no edge stage at all.
        edge_not_applicable = {
            record.path
            for record in records
            if record.edge_spectral_profile is None and edge_profile_not_applicable(record.duration)
        }
        # Readiness rule: a track is complete once every *available* stage is done. Without
        # essentia the key stage can never run, so it does not block «Perfiles completos».
        active = self._active_stages()
        required = [field for stage, field, _, _ in active if stage != "edge"]
        ready_paths = {
            record.path
            for record in records
            if all(getattr(record, field) is not None for field in required)
            and (record.edge_spectral_profile is not None or record.path in edge_not_applicable)
        }
        ready = len(ready_paths)
        unanalyzable = self._unanalyzable(records, ready_paths)
        state = "idle" if not records else "complete" if ready == len(records) else self.state
        pending = {
            stage: sum(_needs_stage(record, stage, field) for record in records) for stage, field, _, _ in STAGES
        }
        runnable = {stage for stage, *_ in active}
        failed = self.failed & {record.path for record in records}
        has_key = "key" in pending
        return {
            "state": state,
            "totalTracks": len(records),
            "readyCount": ready,
            # spectral, danceability, edge and key: ready + pending per analysis.
            **{f"{stage}ReadyCount": count for stage, count in counts.items()},
            **{f"{stage}PendingCount": count for stage, count in pending.items()},
            # Additive: False when essentia cannot be imported and the key stage is skipped.
            **({"keyAvailable": "key" in runnable} if has_key else {}),
            "edgeNotApplicableCount": len(edge_not_applicable),
            # pendingCount excludes unanalyzable tracks; ready + pending + unanalyzable = total.
            "pendingCount": len(records) - ready - len(unanalyzable),
            "unanalyzableCount": len(unanalyzable),
            "failedCount": len(failed),
            "estimatedRemainingSeconds": self._estimate_remaining(
                {stage: count for stage, count in pending.items() if stage in runnable}
            ),
        }

    def execute(
        self, method: str, params: dict[str, Any], token: ScanCancellationToken, emit: Callable[[dict[str, Any]], None]
    ) -> dict[str, Any]:
        if set(params) != PROFILE_FIELDS[method]:
            raise BackendError("invalid_params", "Missing or unexpected profile fields")
        if method == "profiles.settings.get":
            return self.backend.preferences.get_profiles()
        if method == "profiles.settings.update":
            result = self.backend.preferences.update_profiles(params)
            self._invalidate_contexts(scoring_only=True)
            return result
        if method == "profiles.status":
            return self.status()
        self._invalidate_contexts()
        self.invalidate()
        status = self.status()
        if token.is_cancelled:
            self.state = "cancelled"
        # Undecodable tracks are still retried: a retry costs one decode and never hides a fix.
        elif (status["pendingCount"] or status["unanalyzableCount"]) and not dependencies_available():
            self.state = "unavailable"
        elif status["pendingCount"] or status["unanalyzableCount"]:
            self._complete(token, emit)
            self.state = "cancelled" if token.is_cancelled else "partial"
        return {**self.backend._library(), "cancelled": token.is_cancelled, "status": self.status()}

    def _invalidate_contexts(self, *, scoring_only: bool = False) -> None:
        self.backend.invalidate_review()
        self.backend.live.invalidate()
        if not scoring_only:
            self.backend.editor.invalidate()
            self.backend.loudness.invalidate()
        self.backend.invalidate_optional_ai()

    def _drain_commits(self) -> None:
        with self._commit_lock:
            pass

    def _complete(self, token: ScanCancellationToken, emit: Callable[[dict[str, Any]], None]) -> None:
        subscribe = getattr(token, "subscribe", None)
        retire = subscribe(self._drain_commits) if callable(subscribe) else lambda: None
        stages = self._active_stages()
        pending = {
            stage: sum(_needs_stage(record, stage, field) for record in self.backend._records())
            for stage, field, _, _ in stages
        }
        try:
            with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="xfinaudio-profile") as pool:
                for stage, field, version, adapter in stages:
                    if token.is_cancelled:
                        break
                    paths = [
                        Path(record.path) for record in self.backend._records() if _needs_stage(record, stage, field)
                    ]
                    pending[stage] = len(paths)
                    done = ready = failed = analyzed = 0
                    total = len(paths)
                    started = _clock()

                    def progress(done: int, ready: int, failed: int, *, stage=stage, total=total) -> None:
                        emit(
                            {
                                "phase": "profiles",
                                "stage": stage,
                                "processedCount": done,
                                "totalCount": total,
                                "readyCount": ready,
                                "failedCount": failed,
                                "estimatedRemainingSeconds": self._estimate_remaining(pending),
                            }
                        )

                    progress(done, ready, failed)
                    analyzer = adapter()
                    batch = 1 if stage in SERIAL_STAGES else self.max_workers
                    # Bounded batches avoid submitting an entire large library;
                    # a cancelled job drains only the current at-most-two calls.
                    for offset in range(0, len(paths), batch):
                        if token.is_cancelled:
                            break
                        futures = [
                            pool.submit(self._analyze, analyzer, path) for path in paths[offset : offset + batch]
                        ]
                        for future in futures:
                            path, identity, profile = future.result()
                            with self._commit_lock:
                                if token.is_cancelled:
                                    break
                                success = self._persist(path, identity, profile, field, version)
                            done += 1
                            ready += int(success)
                            failed += int(not success)
                            pending[stage] -= int(success)
                            if not success:
                                self.failed.add(str(path))
                                if identity is not None and profile is None:
                                    self._note_failure(str(path), stage, identity)
                            elif stage in self.decode_failures.get(str(path), ((), {}))[1]:
                                self._clear_failure(str(path), stage)
                            progress(done, ready, failed)
                        analyzed += len(futures)
                        # A cancelled batch measured unfinished decodes, so only a batch that
                        # fully committed tells the honest per-track time of its stage.
                        if done == analyzed:
                            self._measure(stage, analyzed, started)
        finally:
            retire()

    def _analyze(self, analyzer: Any, path: Path) -> tuple[Path, tuple[object, ...] | None, Any]:
        identity = _identity(path, self.backend.roots)
        profile = None
        if identity is not None:
            try:
                profile = analyzer.analyze(path)
            except Exception:
                LOGGER.exception("Original profile analysis failed")
        return path, identity, profile

    def _persist(self, path: Path, identity: tuple[object, ...] | None, profile: Any, field: str, version: int) -> bool:
        if (
            identity is None
            or profile is None
            or profile.analysis_version != version
            or _identity(path, self.backend.roots) != identity
        ):
            return False
        try:
            saved = getattr(self.backend.repository, f"update_{field}")(
                str(path), profile, expected_file_identity=(identity[4], identity[3])
            )
            return bool(saved) and _identity(path, self.backend.roots) == identity
        except Exception:
            LOGGER.exception("Profile persistence failed")
            return False
