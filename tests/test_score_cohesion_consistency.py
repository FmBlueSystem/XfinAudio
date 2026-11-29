"""T2/S4: generation and every rescoring path score with the user's spectral cohesion."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fixtures.cohesion_zero_library import base_cut_library, library, snapshot
from xfinaudio.application.playlist_edit_assessment import assess_playlist_edit
from xfinaudio.audio.spectral_profile import CURRENT_ANALYSIS_VERSION
from xfinaudio.headless.backend import HeadlessBackend
from xfinaudio.headless.prep import generate_plan
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.playlist_service import (
    PlaylistRecommendation,
    recommend_playlist,
    recommendation_reordered,
    recommendation_swapped,
)
from xfinaudio.recommendation.prep_copilot import DJSetIntent, build_prep_copilot_plan
from xfinaudio.recommendation.scoring import TransitionScoringConfig, score_transition
from xfinaudio.recommendation.strategies import default_strategy_registry

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "cohesion_zero_golden.json").read_text(encoding="utf-8"))
COHESION = 0.5
PENALTY = "Penalización de color espectral aplicada"
INTENT = DJSetIntent(name="cohesion", strategy="harmonic_journey", target_track_count=8)


def recomputed(recommendation: PlaylistRecommendation, cohesion: float, weights=None) -> list[float]:
    config = TransitionScoringConfig(
        weights=weights or recommendation.strategy.weights,
        spectral_cohesion=cohesion,
    )
    tracks = recommendation.ordered_tracks
    pairs = zip(tracks, tracks[1:], strict=False)
    return [score_transition(left, right, config=config).total_score for left, right in pairs]


def colour_changes(tracks: list[TrackRecord]) -> list[int]:
    return [
        index
        for index, (left, right) in enumerate(zip(tracks, tracks[1:], strict=False))
        if left.spectral_profile is not None
        and right.spectral_profile is not None
        and left.spectral_profile.dominant_color != right.spectral_profile.dominant_color
    ]


def penalised(recommendation: PlaylistRecommendation) -> list[int]:
    return [
        index
        for index, score in enumerate(recommendation.transition_scores)
        if any(warning.startswith(PENALTY) for warning in score.warnings)
    ]


def assert_scored_at(recommendation: PlaylistRecommendation, cohesion: float, *, needs_change: bool = True) -> None:
    assert [score.total_score for score in recommendation.transition_scores] == recomputed(recommendation, cohesion)
    changes = colour_changes(recommendation.ordered_tracks)
    assert changes or not needs_change, "the fixture order must contain a colour change"
    assert penalised(recommendation) == changes
    assert recommendation.total_score == sum(score.total_score for score in recommendation.transition_scores)


def balanced(plan) -> PlaylistRecommendation:
    return next(variant.recommendation for variant in plan.variants if variant.name == "balanced")


def test_generated_plan_stores_scores_at_the_users_cohesion() -> None:
    plan = build_prep_copilot_plan(library(), INTENT, spectral_cohesion=COHESION)
    for variant in plan.variants:
        assert_scored_at(variant.recommendation, COHESION)


def test_headless_generate_plan_stores_scores_at_the_users_cohesion() -> None:
    plan = generate_plan(library(), INTENT, lambda _stage: None, spectral_cohesion=COHESION)
    for variant in plan.variants:
        assert_scored_at(variant.recommendation, COHESION)


def test_recommend_playlist_stores_scores_at_the_users_cohesion() -> None:
    recommendation = recommend_playlist(library(), "harmonic_journey", target_count=8, spectral_cohesion=COHESION)
    assert_scored_at(recommendation, COHESION)


def test_a_no_op_rescore_of_a_fresh_list_changes_nothing() -> None:
    fresh = balanced(build_prep_copilot_plan(library(), INTENT, spectral_cohesion=COHESION))
    same = recommendation_reordered(fresh, [track.path for track in fresh.ordered_tracks], spectral_cohesion=COHESION)
    assert same.transition_scores == fresh.transition_scores
    assert same.total_score == fresh.total_score


def test_a_replacement_changes_only_the_two_transitions_it_touches() -> None:
    tracks = library()
    fresh = balanced(build_prep_copilot_plan(tracks, INTENT, spectral_cohesion=COHESION))
    listed = {track.path for track in fresh.ordered_tracks}
    spare = next(track for track in tracks if track.path not in listed)
    k = len(fresh.ordered_tracks) // 2
    edited = recommendation_swapped(fresh, fresh.ordered_tracks[k].path, spare, spectral_cohesion=COHESION)

    assert edited.ordered_tracks[k] == spare
    changed = [
        index
        for index, (before, after) in enumerate(zip(fresh.transition_scores, edited.transition_scores, strict=True))
        if before != after
    ]
    assert set(changed) <= {k - 1, k}
    untouched = [index for index in range(len(fresh.transition_scores)) if index not in {k - 1, k}]
    for index in untouched:
        assert edited.transition_scores[index] == fresh.transition_scores[index]


def test_edit_assessment_uses_the_same_cohesion() -> None:
    tracks = library()
    order = [track.path for track in balanced(build_prep_copilot_plan(tracks, INTENT)).ordered_tracks]
    assessment = assess_playlist_edit(order, tracks, spectral_cohesion=COHESION)
    build_weights = default_strategy_registry().get("build").weights
    scores = [score.total_score for score in assessment.recommendation.transition_scores]
    assert scores == recomputed(assessment.recommendation, COHESION, build_weights)
    assert penalised(assessment.recommendation) == colour_changes(assessment.recommendation.ordered_tracks)
    assert PENALTY in assessment.description


@pytest.mark.parametrize("key", sorted(GOLDEN))
def test_cohesion_zero_matches_the_base_golden(key: str) -> None:
    """Golden captured from base d8218df with tests/fixtures/cohesion_zero_library.snapshot(0.0).

    Run on the tracks base's 25-track variant cut kept (`base_cut_library`), so the
    T3 slot-sized cut cannot change which tracks the plan sees.
    """
    assert json.loads(json.dumps(snapshot(0.0, tracks=base_cut_library())))[key] == GOLDEN[key]


# --- Production callers read the user's setting (default 0.5) -------------------


def seeded_coloured(tmp_path: Path) -> tuple[HeadlessBackend, list[TrackRecord]]:
    root = tmp_path / "music"
    root.mkdir()
    records = [track.model_copy(update={"path": str(root / Path(track.path).name)}) for track in library()[:8]]
    for record in records:
        Path(record.path).touch()
    backend = HeadlessBackend(tmp_path / "data")
    backend.roots = [root]
    backend.repository.save_scan_results(records)
    for record in records:
        assert record.spectral_profile is not None
        profile = record.spectral_profile.model_copy(
            update={"centroid_hz": 1000.0, "rolloff_hz": 2000.0, "analysis_version": CURRENT_ANALYSIS_VERSION}
        )
        assert backend.repository.update_spectral_profile(record.path, profile)
    by_path = {track.path: track for track in backend.repository.list_tracks()}
    return backend, [by_path[record.path] for record in records]


def test_backend_generation_review_and_saved_list_apply_the_users_cohesion(tmp_path: Path) -> None:
    backend, records = seeded_coloured(tmp_path)
    assert backend.preferences.spectral_cohesion() == COHESION

    backend.execute("prep.generate", {"targetTrackCount": 6})
    assert backend.review is not None
    # The optimizer may avoid every colour change here; the scale must still be 0.5.
    assert_scored_at(backend.review.recommendation, COHESION, needs_change=False)

    order = [record.path for record in records]
    playlist = backend.playlists.create("Saved coloured", order)
    opened = backend.execute("playlist.open", {"playlistId": playlist.id})
    expected = assess_playlist_edit(order, records, spectral_cohesion=COHESION)
    assert opened["transitionScores"] == [score.total_score for score in expected.recommendation.transition_scores]
    assert backend.review is not None
    assert colour_changes(records)
    assert penalised(backend.review.recommendation) == colour_changes(records)


def test_backend_playlist_editor_preview_applies_the_users_cohesion(tmp_path: Path) -> None:
    backend, records = seeded_coloured(tmp_path)
    playlist = backend.playlists.create("Saved coloured", [record.path for record in records])
    opened = backend.execute("playlist.edit.open", {"playlistId": playlist.id})
    ids = [track["id"] for track in opened["tracks"]]
    preview = backend.execute(
        "playlist.edit.preview",
        {"editId": opened["editId"], "trackIds": ids, "request": f"shorten to {len(ids)} tracks"},
    )
    assert PENALTY in preview["assessment"]["description"]
