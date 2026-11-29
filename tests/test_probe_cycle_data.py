"""Verifier probes for S12 (track length check) and S13 (unanalyzable profile status)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_headless_profiles_status import VERSION, _Backend, _completion, _library
from tests.test_track_length_check import _check, _track
from xfinaudio.headless import profiles as profiles_module
from xfinaudio.library.scan_service import ScanCancellationToken


def _stages(fail: dict[str, bool]) -> tuple:
    """Edge or spectral fail on 1.flac while ``fail[stage]`` is True (mutable between runs)."""

    def analyzer(stage: str) -> type:
        class Analyzer:
            def analyze(self, path: Path):
                if fail.get(stage) and Path(path).name == "1.flac":
                    return None
                return SimpleNamespace(analysis_version=VERSION)

        return Analyzer

    return (
        ("spectral", "spectral_profile", VERSION, analyzer("spectral")),
        ("danceability", "danceability_profile", VERSION, analyzer("danceability")),
        ("edge", "edge_spectral_profile", VERSION, analyzer("edge")),
    )


def _run(completion):
    return completion.execute("profiles.complete", {}, ScanCancellationToken(), lambda event: None)["status"]


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root, records = _library(tmp_path, 2)
    fail = {"edge": True}
    monkeypatch.setattr(profiles_module, "STAGES", _stages(fail))
    monkeypatch.setattr(profiles_module, "dependencies_available", lambda: True)
    backend = _Backend(records, root)
    return backend, fail


def _parts(status):
    assert status["totalTracks"] == status["readyCount"] + status["pendingCount"] + status["unanalyzableCount"]
    return status["readyCount"], status["pendingCount"], status["unanalyzableCount"]


def test_s13_success_after_two_failures_clears_unanalyzable(setup) -> None:
    backend, fail = setup
    completion = _completion(backend)
    _run(completion), _run(completion)
    assert _parts(completion.status()) == (1, 0, 1)
    fail["edge"] = False
    assert _parts(_run(completion)) == (2, 0, 0)


def test_s13_a_success_between_failures_restarts_the_count(setup) -> None:
    backend, fail = setup
    completion = _completion(backend)
    _run(completion)
    fail["edge"] = False
    _run(completion)
    # Drop the stored edge profile so the stage runs again on the same file.
    for record in backend._records():
        if record.path.endswith("1.flac"):
            record.edge_spectral_profile = None
    fail["edge"] = True
    assert _parts(_run(completion)) == (1, 1, 0)


def test_s13_one_failure_of_another_stage_does_not_count_for_this_one(setup) -> None:
    backend, fail = setup
    fail.update(edge=True, spectral=True)
    completion = _completion(backend)
    assert _parts(_run(completion)) == (1, 1, 0)
    fail.update(edge=True, spectral=False)
    # spectral recovered (its count cleared); edge failed twice on the same file
    assert _parts(_run(completion)) == (1, 0, 1)
    assert completion.decode_failures[next(iter(completion.decode_failures))][1] == {"edge": 2}


def test_s13_a_new_process_forgets_the_marker_so_the_track_is_pending_again(setup) -> None:
    backend, _ = setup
    completion = _completion(backend)
    _run(completion), _run(completion)
    assert _parts(completion.status()) == (1, 0, 1)
    restarted = _completion(backend)
    assert _parts(restarted.status()) == (1, 1, 0)


@pytest.mark.parametrize(
    ("durations", "warns"),
    [
        ([180.0, 400.0, 400.0], False),  # 3:00 exactly is not short
        ([179.99, 400.0, 400.0], True),
        ([100.0, 300.0, 300.0], False),  # median exactly 300 s is not long
        ([100.0, 300.01, 300.01], True),
        ([100.0, 290.0, 320.0, 400.0], True),  # even count: median 305
        ([100.0, 280.0, 310.0, 400.0], False),  # even count: median 295
        ([100.0, 0.0, -5.0, 400.0, 400.0], True),  # zero/negative durations are unknown
    ],
)
def test_s12_thresholds(durations, warns) -> None:
    tracks = [_track(f"/m/{i}.flac", f"T{i}", d) for i, d in enumerate(durations)]
    check = _check(tracks)
    assert check is not None
    assert check.status == ("needs_review" if warns else "ready")


def test_s12_median_uses_distinct_paths() -> None:
    long = _track("/m/long.flac", "Long", 400.0)
    tracks = [
        _track("/m/s.flac", "S", 100.0),
        long,
        long,
        long,
        long,
        _track("/m/b.flac", "B", 200.0),
        _track("/m/c.flac", "C", 250.0),
    ]
    check = _check(tracks)
    assert check is not None and check.status == "ready"  # distinct median 225 s


def test_s12_names_at_most_five_and_never_blocks() -> None:
    tracks = [_track(f"/m/s{i}.flac", f"S{i}", 100.0 + i) for i in range(7)]
    tracks += [_track(f"/m/l{i}.flac", f"L{i}", 400.0) for i in range(9)]
    check = _check(tracks)
    assert check is not None and check.status == "needs_review"
    assert check.detail.startswith("Hay 7 versiones cortas (menos de 3:00) en un set de pistas largas: ")
    assert "S4 1:44 y 2 más — exportación permitida" in check.detail
