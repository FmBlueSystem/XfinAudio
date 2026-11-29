"""Profile stages are available one by one: a missing essentia skips only the key stage (S4, L19 A1)."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from xfinaudio.headless import profiles as profiles_module
from xfinaudio.headless.profiles import ProfileCompletion
from xfinaudio.library.scan_service import ScanCancellationToken

if TYPE_CHECKING:
    from xfinaudio.headless.backend import HeadlessBackend

FIELDS = ("spectral_profile", "danceability_profile", "edge_spectral_profile", "key_estimate")


class _Repository:
    def __init__(self, records: list[SimpleNamespace]) -> None:
        self.records = records

    def __getattr__(self, name: str) -> Any:
        field = name.removeprefix("update_")
        if not name.startswith("update_") or field not in FIELDS:
            raise AttributeError(name)

        def update(path: str, profile: object, *, expected_file_identity: object) -> bool:
            for record in self.records:
                if record.path == path:
                    setattr(record, field, profile)
                    return True
            return False

        return update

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


def _setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, analysed: bool = False
) -> tuple[ProfileCompletion, list[SimpleNamespace], list[tuple[str, str]]]:
    root = tmp_path.resolve()
    done = SimpleNamespace(analysis_version=1)
    records = []
    for index in range(2):
        path = root / f"{index}.flac"
        path.write_bytes(b"fLaC")
        profiles = dict.fromkeys(FIELDS[:3], done if analysed else None)
        records.append(SimpleNamespace(path=str(path), duration=300.0, key_estimate=None, **profiles))
    calls: list[tuple[str, str]] = []

    def analyzer(stage: str) -> type:
        class RecordingAnalyzer:
            def analyze(self, path: Path) -> SimpleNamespace:
                calls.append((stage, Path(path).name))
                return SimpleNamespace(analysis_version=1)

        return RecordingAnalyzer

    stages = tuple((stage, field, 1, analyzer(stage)) for stage, field, *_ in profiles_module.STAGES)
    monkeypatch.setattr(profiles_module, "STAGES", stages)
    completion = ProfileCompletion(cast("HeadlessBackend", _Backend(records, root)))
    completion.max_workers = 2
    return completion, records, calls


def _block_essentia(monkeypatch: pytest.MonkeyPatch) -> None:
    # A ``None`` entry makes ``import essentia.standard`` raise ImportError, as a missing wheel would.
    monkeypatch.setitem(sys.modules, "essentia", None)
    monkeypatch.setitem(sys.modules, "essentia.standard", None)


def _fake_essentia(monkeypatch: pytest.MonkeyPatch) -> None:
    package = types.ModuleType("essentia")
    standard = types.ModuleType("essentia.standard")
    monkeypatch.setitem(sys.modules, "essentia", package)
    monkeypatch.setitem(sys.modules, "essentia.standard", standard)


def test_without_essentia_the_other_stages_run_and_only_the_key_stage_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_essentia(monkeypatch)
    completion, records, calls = _setup(tmp_path, monkeypatch)
    progress: list[dict[str, Any]] = []

    result = completion.execute("profiles.complete", {}, ScanCancellationToken(), progress.append)

    assert sorted(calls) == sorted(
        (stage, f"{index}.flac") for stage in ("spectral", "danceability", "edge") for index in range(2)
    )
    assert {event["stage"] for event in progress} == {"spectral", "danceability", "edge"}
    assert all(record.spectral_profile is not None and record.key_estimate is None for record in records)
    status = result["status"]
    assert status["keyAvailable"] is False
    assert (status["keyReadyCount"], status["keyPendingCount"]) == (0, 2)
    assert (status["spectralPendingCount"], status["danceabilityPendingCount"], status["edgePendingCount"]) == (0, 0, 0)
    # Readiness rule: a track is complete once every *available* stage is done.
    assert (status["state"], status["readyCount"], status["pendingCount"]) == ("complete", 2, 0)
    assert status["failedCount"] == 0
    assert status["estimatedRemainingSeconds"] == 0


def test_with_essentia_every_stage_runs_and_the_key_stage_counts_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_essentia(monkeypatch)
    completion, records, calls = _setup(tmp_path, monkeypatch)
    progress: list[dict[str, Any]] = []

    before = completion.status()
    result = completion.execute("profiles.complete", {}, ScanCancellationToken(), progress.append)

    assert before["keyAvailable"] is True
    assert (before["readyCount"], before["pendingCount"], before["keyPendingCount"]) == (0, 2, 2)
    assert {stage for stage, _ in calls} == {"spectral", "danceability", "edge", "key"}
    assert {event["stage"] for event in progress} == {"spectral", "danceability", "edge", "key"}
    status = result["status"]
    assert status["keyAvailable"] is True
    assert (status["state"], status["readyCount"], status["keyReadyCount"], status["keyPendingCount"]) == (
        "complete",
        2,
        2,
        0,
    )


def test_readiness_counts_the_key_stage_only_when_essentia_is_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_essentia(monkeypatch)
    completion, _, _ = _setup(tmp_path, monkeypatch, analysed=True)
    available = completion.status()
    # Every other stage is done but the key is not: with essentia, the track still owes work.
    assert (available["state"], available["readyCount"], available["pendingCount"]) == ("idle", 0, 2)

    _block_essentia(monkeypatch)
    completion, _, _ = _setup(tmp_path, monkeypatch, analysed=True)
    blocked = completion.status()
    # Without essentia the key stage can never run, so it never blocks «Perfiles completos».
    assert (blocked["state"], blocked["readyCount"], blocked["pendingCount"]) == ("complete", 2, 0)
    assert (blocked["keyAvailable"], blocked["keyPendingCount"]) == (False, 2)
    assert blocked["estimatedRemainingSeconds"] == 0

    # A job with nothing left to run stays complete; it neither reports «unavailable» nor runs the key stage.
    result = completion.execute("profiles.complete", {}, ScanCancellationToken(), lambda _event: None)
    assert result["status"]["state"] == "complete"
