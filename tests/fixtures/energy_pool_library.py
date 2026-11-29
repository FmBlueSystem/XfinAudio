"""Deterministic library where the high-energy tracks rank low by similarity (T3/S6).

The opening is an E7 Pop & Dance track at 123 BPM in 11A. Forty E7 tracks share
both of its tags, so the similarity ranking (BPM bucket, key bucket, tag
overlap, then energy distance) puts every one of them ahead of the thirty
E8-E9 tracks, which share only one tag. The E8-E9 tracks are still fully
compatible: same tempo neighbourhood and keys within one Camelot step.
"""

from __future__ import annotations

from xfinaudio.library.models import TrackRecord

OPENING = "/lib/opening.flac"
KEYS = ("11A", "10A", "12A")
GENRE = "Pop & Dance"
# More similar E7 tracks than the largest pool (150), so a cut by similarity alone
# fills the whole pool before any E8-E9 track.
WIDE_E7_COUNT = 200


def _track(path: str, index: int, energy: int, tags: list[str]) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=f"Title {path.rsplit('/', 1)[-1]}",
        artist=f"Artist {path.rsplit('/', 1)[-1]}",
        bpm=122.0 + (index % 5) * 0.5,
        camelot_key=KEYS[index % len(KEYS)],
        energy_level=energy,
        genre=GENRE,
        tags=tags,
        duration=300.0,
        metadata_status="complete",
    )


def library(*, high_count: int = 30, low_count: int = 40) -> list[TrackRecord]:
    opening = _track(OPENING, 0, 7, ["pop", "dance"])
    opening = opening.model_copy(update={"bpm": 123.0, "camelot_key": "11A"})
    similar_e7 = [_track(f"/lib/e7-{index:02d}.flac", index, 7, ["pop", "dance"]) for index in range(low_count)]
    high = [
        _track(f"/lib/e{8 + index % 2}-{index:02d}.flac", index, 8 + index % 2, ["pop"]) for index in range(high_count)
    ]
    return [opening, *similar_e7, *high]


def ramp_library() -> list[TrackRecord]:
    """An E4 opening over levels E3-E8, for arc shapes that climb."""
    opening = _track("/lib/ramp-opening.flac", 0, 4, ["pop", "dance"]).model_copy(
        update={"bpm": 123.0, "camelot_key": "11A"}
    )
    others = [
        _track(f"/lib/ramp-e{3 + index % 6}-{index:02d}.flac", index, 3 + index % 6, ["pop", "dance"])
        for index in range(60)
    ]
    return [opening, *others]
