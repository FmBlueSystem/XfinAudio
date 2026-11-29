"""Deterministic all-fixed-tempo library for the variable-tempo gate differential test.

Uses only APIs that existed before variable tempo (base 44c5c41), so the same
function can be run against that code to capture the expected output.
"""

from __future__ import annotations

import random

from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.optimizer import _lazy_bpm_neighbors
from xfinaudio.recommendation.playlist_service import recommend_playlist

KEYS = ("7A", "8A", "9A", "8B", "9B", "10A")
GENRES = ("House", "Disco", "Funk")


def library(seed: int = 20261128, size: int = 36) -> list[TrackRecord]:
    rng = random.Random(seed)
    tracks = []
    for index in range(size):
        bpm = round(rng.choice((rng.uniform(96, 132), rng.uniform(60, 66), rng.uniform(120, 128))), 2)
        tracks.append(
            TrackRecord(
                path=f"/lib/{index:02d}.flac",
                title=f"T{index:02d}",
                artist=f"A{index % 9}",
                bpm=bpm,
                camelot_key=rng.choice(KEYS),
                energy_level=rng.randint(3, 9),
                genre=rng.choice(GENRES),
                tags=[rng.choice(GENRES)],
                metadata_status="complete",
            )
        )
    return tracks


CASES = (
    ("harmonic_journey", None, None, None),
    ("warmup", "/lib/00.flac", None, None),
    ("same_energy", None, 8, "warmup"),
    ("build", "/lib/03.flac", 10, "build"),
    ("peak_time", None, 6, "peak_time"),
)


def generated_lists() -> dict[str, list[str]]:
    tracks = library()
    out: dict[str, list[str]] = {}
    for strategy, start, count, arc in CASES:
        result = recommend_playlist(
            tracks,
            strategy,
            controls=DJControls(start_path=start) if start else None,
            target_count=count,
            arc_strategy=arc,
        )
        out[f"{strategy}|{start}|{count}|{arc}"] = [item.path for item in result.ordered_tracks]
    return out


def neighbour_sets(ceiling: float = 3.0) -> dict[str, list[str]]:
    tracks = sorted(library(), key=lambda item: item.path)
    neighbors, _unknown, expand_frontier = _lazy_bpm_neighbors(tracks, ceiling)
    out = {tracks[index].path: [tracks[item].path for item in neighbors(index)] for index in range(len(tracks))}
    out["frontier:0,1"] = sorted(tracks[item].path for item in expand_frontier({0, 1}))
    return out
