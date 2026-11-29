"""Deterministic library whose energy domain spans only E7-E8 (T10/L32).

The opening is an E7 Pop & Dance track at 123 BPM in 11A. Forty E7 tracks sit in
keys compatible with it (11A, 10A, 12A, 11B), and so do eight E8 tracks. Three
more E8 tracks sit in 2B, 5B and 8B: each clashes with the opening, with every
compatible key and with the other two. Their tempos (119, 123, 127 BPM) are each
within the BPM gate of the E7 tracks but not of one another, so like the real
1980s pool they cannot be chained into a run of their own.

On main 0145619 the one-level domain made every E8 slot worth about the whole
arc weight, and the optimizer paid two key clashes to use each clashing track.
"""

from __future__ import annotations

from xfinaudio.library.models import TrackRecord

OPENING = "/narrow/opening.flac"
GENRE = "Pop & Dance"
COMPATIBLE_KEYS = ("11A", "10A", "12A", "11B")
CLASHING = (("2B", 119.0), ("5B", 123.0), ("8B", 127.0))


def _track(path: str, index: int, energy: int, key: str) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=f"Title {path.rsplit('/', 1)[-1]}",
        artist=f"Artist {path.rsplit('/', 1)[-1]}",
        bpm=122.0 + (index % 5) * 0.5,
        camelot_key=key,
        energy_level=energy,
        genre=GENRE,
        tags=["pop", "dance"],
        duration=300.0,
        metadata_status="complete",
    )


def narrow_library(*, low_count: int = 40, compatible_high: int = 8) -> list[TrackRecord]:
    opening = _track(OPENING, 0, 7, "11A").model_copy(update={"bpm": 123.0})
    low = [
        _track(f"/narrow/e7-{index:02d}.flac", index, 7, COMPATIBLE_KEYS[index % len(COMPATIBLE_KEYS)])
        for index in range(low_count)
    ]
    compatible = [
        _track(f"/narrow/e8-ok-{index:02d}.flac", index, 8, COMPATIBLE_KEYS[index % len(COMPATIBLE_KEYS)])
        for index in range(compatible_high)
    ]
    clashing = [
        _track(f"/narrow/e8-clash-{index:02d}.flac", index, 8, key).model_copy(update={"bpm": bpm})
        for index, (key, bpm) in enumerate(CLASHING)
    ]
    return [opening, *low, *compatible, *clashing]
