"""Deterministic library for the opening-anchored BPM band and the key-clash penalty (T14).

``band_library``: the opening is an E6 track at 120 BPM in 8A. Sixteen E6/E7
tracks sit at 118-124 BPM. A bridge of nine tracks climbs 2.5 % a step from
123 to about 150 BPM while its energy rises to E9, and six E9 tracks wait at
150-152.5 BPM. Every key is 8A, so only tempo and energy separate them.
Without an anchor band a peak-time arc walks the bridge to the fast E9
tracks: 118 -> 151 BPM, 28 % over twenty tracks.

``clash_pool``: a five-track pool where the last slot is contested by a
compatible lower-energy candidate and a clashing higher-energy one.
"""

from __future__ import annotations

from xfinaudio.library.models import TrackRecord

BAND_OPENING = "/band/opening.flac"
CLASH_OPENING = "/clash/opening.flac"


def _track(path: str, energy: int, bpm: float, key: str = "8A", duration: float | None = 300.0) -> TrackRecord:
    name = path.rsplit("/", 1)[-1].removesuffix(".flac")
    return TrackRecord(
        path=path,
        title=f"Title {name}",
        artist=f"Artist {name}",
        bpm=bpm,
        camelot_key=key,
        energy_level=energy,
        genre="Pop",
        tags=["pop"],
        duration=duration,
        metadata_status="complete",
    )


def band_library(
    *, near_count: int = 16, unknown_duration_near: int | None = None, near_duration: float = 300.0
) -> list[TrackRecord]:
    """``unknown_duration_near`` names one near track, by index, that has no duration.

    ``near_duration`` is how long every other near track runs.
    """
    opening = _track(BAND_OPENING, 6, 120.0)
    bridge = [_track(f"/band/bridge-{k:02d}.flac", min(9, 6 + k // 3), round(120 * 1.025**k, 2)) for k in range(1, 10)]
    fast = [_track(f"/band/fast-{k:02d}.flac", 9, 150.0 + k * 0.5) for k in range(6)]
    near = [
        _track(
            f"/band/near-{k:02d}.flac",
            6 + k % 2,
            118.0 + (k % 7),
            duration=None if k == unknown_duration_near else near_duration,
        )
        for k in range(near_count)
    ]
    return [opening, *bridge, *fast, *near]


def clash_pool(*, opening_energy: int, low_energy: int, compatible_energy: int, clash_energy: int) -> list[TrackRecord]:
    return [
        _track(CLASH_OPENING, opening_energy, 123.0),
        _track("/clash/a.flac", opening_energy, 123.5),
        _track("/clash/b.flac", opening_energy, 124.0, "9A"),
        _track("/clash/compatible.flac", compatible_energy, 122.5),
        _track("/clash/clashing.flac", clash_energy, 123.2, "3B"),
        _track("/clash/low.flac", low_energy, 122.0),
    ]
