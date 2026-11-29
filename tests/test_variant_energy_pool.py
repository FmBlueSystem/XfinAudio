"""T3/S6: each prep variant's pool keeps the energy range its arc needs."""

from __future__ import annotations

from tests.fixtures.energy_pool_library import GENRE, OPENING, WIDE_E7_COUNT, library, ramp_library
from xfinaudio.headless.prep import generate_plan
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.playlist_service import recommend_playlist
from xfinaudio.recommendation.prep_copilot import (
    DJSetIntent,
    PrepCopilotPlan,
    build_prep_copilot_plan,
    intent_traces_an_arc,
)


def _peak_intent(**update: object) -> DJSetIntent:
    base = DJSetIntent(
        name="Peak",
        strategy="peak_time",
        slot_role="peak_time",
        target_track_count=20,
        start_path=OPENING,
        genre_focus=GENRE,
    )
    return base.model_copy(update=update)


def _energies(plan: PrepCopilotPlan, name: str) -> list[int]:
    variant = next(variant for variant in plan.variants if variant.name == name)
    return [track.energy_level or 0 for track in variant.recommendation.ordered_tracks]


def _plan(tracks: list[TrackRecord], intent: DJSetIntent) -> PrepCopilotPlan:
    return generate_plan(tracks, intent, lambda _stage: None)


def test_peak_time_reaches_the_high_tracks_ranked_below_the_openings_level() -> None:
    plan = _plan(library(), _peak_intent())

    for name in ("safe", "balanced", "adventurous"):
        energies = _energies(plan, name)
        assert len(energies) == 20
        high = sum(level >= 8 for level in energies)
        assert high >= 15, (name, energies)


def test_build_prep_copilot_plan_spreads_the_variant_cut_too() -> None:
    # More E7 tracks than the 150-track pool limit: a similarity-only cut keeps no E8+.
    plan = build_prep_copilot_plan(library(low_count=WIDE_E7_COUNT), _peak_intent())

    energies = _energies(plan, "balanced")
    assert sum(level >= 8 for level in energies) >= 15, energies


def test_peak_time_role_spreads_the_upstream_pool_of_a_held_strategy() -> None:
    # `same_genre` alone holds a level; the peak_time role must still reach the E8+
    # tracks the similarity ranking puts below a full pool of E7 tracks.
    plan = _plan(library(low_count=WIDE_E7_COUNT), _peak_intent(strategy="same_genre"))

    for name in ("safe", "balanced", "adventurous"):
        energies = _energies(plan, name)
        assert len(energies) == 20
        assert sum(level >= 8 for level in energies) >= 15, (name, energies)


def test_held_role_keeps_the_similarity_cut_upstream() -> None:
    intent = _peak_intent(strategy="peak_time", slot_role="chill")

    assert intent_traces_an_arc(intent) is False
    assert intent_traces_an_arc(_peak_intent(strategy="same_genre")) is True
    assert intent_traces_an_arc(_peak_intent(strategy="same_genre", slot_role=None)) is False


def test_peak_time_without_high_tracks_still_fills_the_set_at_the_openings_level() -> None:
    plan = _plan(library(high_count=0), _peak_intent())

    for variant in plan.variants:
        energies = [track.energy_level for track in variant.recommendation.ordered_tracks]
        assert len(energies) == 20
        assert set(energies) == {7}
        assert variant.blockers == []


def test_opening_required_tracks_and_closing_are_honoured() -> None:
    required = ["/lib/e7-05.flac", "/lib/e7-30.flac"]
    closing = "/lib/e7-39.flac"
    plan = _plan(library(), _peak_intent(required_paths=required, end_path=closing))

    for variant in plan.variants:
        paths = [track.path for track in variant.recommendation.ordered_tracks]
        assert paths[0] == OPENING
        assert paths[-1] == closing
        assert set(required) <= set(paths)


def test_explicit_order_survives_the_wider_pool() -> None:
    order = [OPENING, "/lib/e7-10.flac", "/lib/e8-00.flac", "/lib/e7-20.flac"]
    result = recommend_playlist(
        library(),
        "peak_time",
        controls=DJControls(manual_order_paths=order),
        arc_strategy="peak_time",
        target_count=20,
    )

    paths = [track.path for track in result.ordered_tracks]
    assert paths[: len(order)] == order
    assert len(paths) == 20


def test_warmup_role_still_climbs() -> None:
    intent = DJSetIntent(
        name="Warm",
        strategy="harmonic_journey",
        slot_role="warmup",
        target_track_count=16,
        start_path="/lib/ramp-opening.flac",
    )
    energies = _energies(_plan(ramp_library(), intent), "balanced")

    assert len(energies) == 16
    assert sum(energies[-4:]) / 4 > sum(energies[:4]) / 4 + 1, energies


def test_flat_strategy_keeps_holding_the_openings_level() -> None:
    intent = DJSetIntent(name="Hold", strategy="same_energy", target_track_count=20, start_path=OPENING)
    energies = _energies(_plan(library(), intent), "balanced")

    assert len(energies) == 20
    assert set(energies) == {7}, energies
