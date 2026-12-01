"""S8 verifier probes: the shared generation allowance and the edit guard invariants."""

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


def _passes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[bool, bool]]:
    seen: list[tuple[bool, bool]] = []
    real = playlist_service._recommend_playlist_pass

    def counting(*args, **kwargs):
        seen.append((kwargs["banded"], kwargs.get("key_clash_charge", True)))
        return real(*args, **kwargs)

    monkeypatch.setattr(playlist_service, "_recommend_playlist_pass", counting)
    return seen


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


def test_the_deadline_spent_mid_call_skips_only_the_later_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    # Readings: 0 sets the deadline at 15; the unbanded fallback is exempt and reads
    # nothing; 10 admits the banded pass; 20 refuses the banded fallback.
    readings = iter([0.0, 10.0, 20.0, 30.0, 40.0])
    seen = _passes(monkeypatch)

    result = _chill(time_budget_seconds=15.0, clock=lambda: next(readings))

    assert seen == [(False, True), (False, False), (True, True)]
    assert result.warnings.count(GENERATION_TIME_BUDGET_WARNING) == 1
    assert len(result.ordered_tracks) == FIXTURE["target_count"]


def test_no_budget_runs_every_pass_and_matches_the_generous_one(monkeypatch: pytest.MonkeyPatch) -> None:
    unbounded = _chill(time_budget_seconds=None)
    generous = _chill(time_budget_seconds=3600.0)
    assert unbounded == generous
    assert GENERATION_TIME_BUDGET_WARNING not in unbounded.warnings


def test_a_spent_budget_keeps_the_charge_guarantee() -> None:
    # The first pass's uncharged fallback is exempt from the allowance, so a
    # spent budget still returns the full list the 2.51.0 guarantee promises.
    spent = _chill(time_budget_seconds=0.0)
    full = _chill(time_budget_seconds=None)
    assert GENERATION_TIME_BUDGET_WARNING in spent.warnings
    assert len(spent.ordered_tracks) == len(full.ordered_tracks) == FIXTURE["target_count"]


def test_a_zero_budget_band_case_warns_once_and_keeps_twenty() -> None:
    result = recommend_playlist(
        band_library(),
        "harmonic_journey",
        controls=DJControls(start_path=BAND_OPENING, manual_order_paths=[BAND_OPENING]),
        target_count=20,
        arc_strategy="peak_time",
        time_budget_seconds=-1.0,
    )
    assert len(result.ordered_tracks) == 20
    assert result.warnings.count(GENERATION_TIME_BUDGET_WARNING) == 1


def test_an_unsized_or_accepted_call_never_reads_past_the_deadline_clock() -> None:
    readings: list[int] = []

    def clock() -> float:
        readings.append(1)
        return 0.0

    recommend_playlist(band_library(), "harmonic_journey", target_count=20, clock=clock)
    # No opening: no band pass, the charged list fills, so only the deadline reading happens.
    assert len(readings) == 1
