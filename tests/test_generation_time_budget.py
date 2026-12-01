"""S8: the generator's extra passes share one time allowance.

`recommend_playlist` may run up to four passes: unbanded, banded, and the
uncharged fallback of either. The first pass always runs; every extra pass
starts only while the call's single monotonic deadline has not passed. When it
has, the fullest list found so far is returned with a warning.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fixtures.bpm_anchor_library import BAND_OPENING, band_library
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation import playlist_service
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.playlist_service import GENERATION_TIME_BUDGET_WARNING, recommend_playlist

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "clash_charge_chill_pool.json").read_text())


def _count_passes(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    passes: list[bool] = []
    real_pass = playlist_service._recommend_playlist_pass

    def counting(*args, **kwargs):
        passes.append(kwargs["banded"])
        return real_pass(*args, **kwargs)

    monkeypatch.setattr(playlist_service, "_recommend_playlist_pass", counting)
    return passes


def _chill(**kwargs):
    tracks = [TrackRecord.model_validate(track) for track in FIXTURE["tracks"]]
    return recommend_playlist(
        tracks,
        FIXTURE["strategy"],
        controls=DJControls(start_path=FIXTURE["start"], manual_order_paths=[FIXTURE["start"]]),
        spectral_cohesion=FIXTURE["spectral_cohesion"],
        target_count=FIXTURE["target_count"],
        arc_strategy=FIXTURE["arc"],
        **kwargs,
    )


def _banded(**kwargs):
    return recommend_playlist(
        band_library(),
        "harmonic_journey",
        controls=DJControls(start_path=BAND_OPENING, manual_order_paths=[BAND_OPENING]),
        target_count=20,
        arc_strategy="peak_time",
        **kwargs,
    )


def _valid(result) -> None:
    assert result.ordered_tracks
    assert len({track.path for track in result.ordered_tracks}) == len(result.ordered_tracks)
    assert len(result.transition_scores) == len(result.ordered_tracks) - 1
    assert result.total_score == sum(score.total_score for score in result.transition_scores)


def test_a_spent_allowance_skips_the_uncharged_fallback_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    passes = _count_passes(monkeypatch)
    # An injected clock that jumps a minute on every reading: the allowance is
    # gone as soon as the first pass returns.
    ticks = iter(range(0, 10_000, 60))

    result = _chill(time_budget_seconds=30.0, clock=lambda: float(next(ticks)))

    assert passes == [False]
    _valid(result)
    assert GENERATION_TIME_BUDGET_WARNING in result.warnings


def test_a_spent_allowance_skips_the_band_and_keeps_the_full_unbanded_list(monkeypatch: pytest.MonkeyPatch) -> None:
    passes = _count_passes(monkeypatch)

    result = _banded(time_budget_seconds=0.0)

    assert passes == [False]
    _valid(result)
    assert len(result.ordered_tracks) == 20
    assert result.warnings.count(GENERATION_TIME_BUDGET_WARNING) == 1


def test_a_generous_allowance_runs_every_pass_without_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    passes = _count_passes(monkeypatch)

    result = _chill(time_budget_seconds=3600.0)

    # The chill pool needs all four: the charged list is short and it drifts.
    assert passes == [False, False, True, True]
    assert len(result.ordered_tracks) == FIXTURE["target_count"]
    assert GENERATION_TIME_BUDGET_WARNING not in result.warnings


def test_the_default_allowance_is_one_deadline_for_every_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    # The deadline is read from the clock once, so the extra passes share it.
    readings: list[float] = []

    def clock() -> float:
        readings.append(0.0)
        return 0.0

    passes = _count_passes(monkeypatch)
    result = _banded(clock=clock)

    assert passes == [False, True]
    assert len(result.ordered_tracks) == 20
    assert GENERATION_TIME_BUDGET_WARNING not in result.warnings
    # One reading sets the deadline and one gates each extra pass.
    assert len(readings) == 2
