"""S4/S6 verifier probes: replacement locality and the non-arc variant cut."""

import pytest

from tests.fixtures.cohesion_zero_library import library
from tests.fixtures.energy_pool_library import OPENING
from tests.fixtures.energy_pool_library import library as energy_library
from xfinaudio.recommendation.playlist_service import recommendation_with_replacement
from xfinaudio.recommendation.prep_copilot import DJSetIntent, _variant_pool_cut, build_prep_copilot_plan
from xfinaudio.recommendation.scoring import score_transition, transition_scoring_config

COHESION = 0.5


@pytest.mark.parametrize("position", [1, 4, 6])
def test_replacement_rescores_only_its_two_neighbouring_transitions(position: int) -> None:
    tracks = library()
    plan = build_prep_copilot_plan(
        tracks, DJSetIntent(name="c", strategy="harmonic_journey", target_track_count=8), spectral_cohesion=COHESION
    )
    fresh = next(v.recommendation for v in plan.variants if v.name == "balanced")
    listed = {t.path for t in fresh.ordered_tracks}
    spare = [t for t in tracks if t.path not in listed]
    edited = recommendation_with_replacement(
        fresh, fresh.ordered_tracks[position].path, spare, spectral_cohesion=COHESION
    )
    assert len(edited.ordered_tracks) == len(fresh.ordered_tracks)
    changed = {
        i for i, (a, b) in enumerate(zip(fresh.transition_scores, edited.transition_scores, strict=True)) if a != b
    }
    assert changed <= {position - 1, position}
    config = transition_scoring_config(edited.strategy.weights, spectral_cohesion=COHESION)
    pairs = zip(edited.ordered_tracks, edited.ordered_tracks[1:], strict=False)
    assert [s.total_score for s in edited.transition_scores] == [
        score_transition(a, b, config=config).total_score for a, b in pairs
    ]


@pytest.mark.parametrize("strategy", ["same_energy", "same_color_energy", "same_vibe", "same_genre", "same_color"])
def test_non_arc_strategies_keep_the_narrow_similarity_cut(strategy: str) -> None:
    for count in (8, 20, 40):
        intent = DJSetIntent(name="h", strategy=strategy, target_track_count=count)
        assert _variant_pool_cut(intent) == (False, max(25, count))
    assert _variant_pool_cut(
        DJSetIntent(name="h", strategy="same_energy", slot_role="chill", target_track_count=20)
    ) == (False, 25)


def test_peak_time_holds_a_high_plateau_after_the_opening() -> None:
    intent = DJSetIntent(
        name="p",
        strategy="peak_time",
        slot_role="peak_time",
        target_track_count=20,
        start_path=OPENING,
        genre_focus="Pop & Dance",
    )
    for variant in build_prep_copilot_plan(energy_library(), intent, spectral_cohesion=COHESION).variants:
        tracks = variant.recommendation.ordered_tracks
        assert tracks[0].path == OPENING
        assert all((t.energy_level or 0) >= 8 for t in tracks[len(tracks) // 2 :]), variant.name
