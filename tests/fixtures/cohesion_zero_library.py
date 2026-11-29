"""Deterministic coloured library for the spectral-cohesion differential test.

Uses only APIs that existed on base d8218df, so the same ``snapshot`` can be
run against that code to capture the cohesion-0.0 golden output.
"""

from __future__ import annotations

import random

from xfinaudio.application.playlist_edit_assessment import assess_playlist_edit
from xfinaudio.audio.spectral_profile import SpectralProfile
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.candidate_pool import build_recommendation_pool
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.playlist_service import (
    PlaylistRecommendation,
    recommendation_swapped,
    recommendation_with_replacement,
)
from xfinaudio.recommendation.prep_copilot import DJSetIntent, build_prep_copilot_plan

KEYS = ("7A", "8A", "9A", "8B", "9B")
GENRES = ("House", "Disco")
PROFILES = {
    "RED": SpectralProfile(red_ratio=0.7, green_ratio=0.2, blue_ratio=0.1, dominant_color="RED"),
    "GREEN": SpectralProfile(red_ratio=0.2, green_ratio=0.7, blue_ratio=0.1, dominant_color="GREEN"),
    "BLUE": SpectralProfile(red_ratio=0.1, green_ratio=0.2, blue_ratio=0.7, dominant_color="BLUE"),
}


def library(seed: int = 20261129, size: int = 30) -> list[TrackRecord]:
    rng = random.Random(seed)
    tracks = []
    for index in range(size):
        tracks.append(
            TrackRecord(
                path=f"/lib/{index:02d}.flac",
                title=f"T{index:02d}",
                artist=f"A{index % 11}",
                bpm=round(rng.uniform(120.0, 124.0), 2),
                camelot_key=rng.choice(KEYS),
                energy_level=rng.randint(5, 8),
                genre=rng.choice(GENRES),
                tags=[rng.choice(GENRES)],
                duration=240.0,
                spectral_profile=PROFILES[rng.choice(tuple(PROFILES))],
                metadata_status="complete",
            )
        )
    return tracks


def _recommendation(recommendation: PlaylistRecommendation) -> dict[str, object]:
    return {
        "paths": [track.path for track in recommendation.ordered_tracks],
        "scores": [
            {
                "total": score.total_score,
                "components": score.component_scores,
                "warnings": score.warnings,
            }
            for score in recommendation.transition_scores
        ],
        "total": recommendation.total_score,
        "warnings": recommendation.warnings,
    }


def base_cut_library() -> list[TrackRecord]:
    """The 25 tracks base d8218df's per-variant re-cut kept, in library order.

    T3 widened that cut to the slot-sized pool, so on the 30-track library the
    plan now sees every track and picks a different order. Feeding the golden
    run the tracks the old cut kept takes the pool out of the comparison: what
    stays pinned is the cohesion-0.0 scoring of generation, swap, replace and
    edit assessment, which the pool change must not touch.
    """
    tracks = library()
    kept = {track.path for track in build_recommendation_pool(tracks, DJControls(), limit=25)}
    return [track for track in tracks if track.path in kept]


def snapshot(spectral_cohesion: float = 0.0, tracks: list[TrackRecord] | None = None) -> dict[str, object]:
    """Generation, swap, replace and edit-assessment output for one cohesion."""
    tracks = library() if tracks is None else tracks
    out: dict[str, object] = {}
    plan = build_prep_copilot_plan(
        tracks,
        DJSetIntent(name="cohesion", strategy="harmonic_journey", target_track_count=8),
        spectral_cohesion=spectral_cohesion,
    )
    for variant in plan.variants:
        out[f"plan|{variant.name}"] = _recommendation(variant.recommendation)
    balanced = next(variant.recommendation for variant in plan.variants if variant.name == "balanced")
    listed = {track.path for track in balanced.ordered_tracks}
    spare = [track for track in tracks if track.path not in listed]
    middle = balanced.ordered_tracks[len(balanced.ordered_tracks) // 2].path
    out["swap"] = _recommendation(
        recommendation_swapped(balanced, middle, spare[0], spectral_cohesion=spectral_cohesion)
    )
    out["replace"] = _recommendation(
        recommendation_with_replacement(balanced, middle, spare, spectral_cohesion=spectral_cohesion)
    )
    assessment = assess_playlist_edit([track.path for track in balanced.ordered_tracks], tracks)
    out["assessment"] = {**_recommendation(assessment.recommendation), "description": assessment.description}
    return out
