"""Deterministic library for the doubtful-key differential test.

Uses only APIs that existed before the key estimate (base a2d50db), so the same
function can be run against that code to capture the expected scores.
"""

from __future__ import annotations

import random

from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.scoring import TransitionScoringConfig, score_transition

KEYS = ("7A", "8A", "9A", "8B", "9B", "10A", "3B")
GENRES = ("House", "Disco", "Funk")


def library(seed: int = 20261128, size: int = 12) -> list[TrackRecord]:
    rng = random.Random(seed)
    return [
        TrackRecord(
            path=f"/lib/{index:02d}.flac",
            title=f"T{index:02d}",
            artist=f"A{index % 5}",
            bpm=round(rng.uniform(118, 128), 2),
            camelot_key=rng.choice(KEYS),
            energy_level=rng.randint(3, 9),
            genre=rng.choice(GENRES),
            tags=[rng.choice(GENRES)],
            metadata_status="complete",
            tempo_variable=index % 7 == 0,
        )
        for index in range(size)
    ]


def pair_scores(tracks: list[TrackRecord] | None = None) -> dict[str, dict[str, object]]:
    tracks = library() if tracks is None else tracks
    out: dict[str, dict[str, object]] = {}
    for config_name, config in (("default", None), ("threshold", TransitionScoringConfig())):
        for left in tracks:
            for right in tracks:
                if left.path == right.path:
                    continue
                score = score_transition(left, right, config=config)
                out[f"{config_name}|{left.path}|{right.path}"] = {
                    "total": score.total_score,
                    "harmonic": score.component_scores.get("harmonic"),
                    "warnings": score.warnings,
                }
    return out
