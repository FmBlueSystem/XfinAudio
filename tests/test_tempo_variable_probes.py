"""Durable probes from the independent verify of variable-tempo BPM (S3, L12).

They pin behaviour already committed: corrupt Serato grids read as no grid, a
variable-tempo track bridges two fixed-tempo tracks the 3 % gate keeps apart, and
the manual-prefix BPM check gives a variable pair the same 2-point allowance.
"""

from __future__ import annotations

import base64
import struct

import pytest

from xfinaudio.library.models import TrackRecord
from xfinaudio.metadata.serato_beatgrid import parse_serato_beatgrid
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.playlist_service import recommend_playlist

PREFIX_WARNING = "Mandatory manual prefix exceeds the BPM ceiling; revise the manual order"


def track(path: str, bpm: float, *, variable: bool = False, key: str = "8A") -> TrackRecord:
    return TrackRecord(
        path=path,
        title=path.strip("/"),
        bpm=bpm,
        camelot_key=key,
        energy_level=5,
        genre="Disco",
        tags=["Disco"],
        metadata_status="complete",
        tempo_variable=variable,
        tempo_marker_count=3 if variable else 1,
    )


def grid_with_count(count: int) -> str:
    """A grid whose header claims ``count`` markers but carries one terminal marker."""
    payload = b"\x01\x00" + struct.pack(">I", count) + struct.pack(">ff", 0.0, 120.0) + b"\x00"
    return base64.b64encode(b"application/octet-stream\x00\x00Serato BeatGrid\x00" + payload).decode()


@pytest.mark.parametrize(
    "value",
    [[], ["@@@###"], [grid_with_count(0)], [grid_with_count(0xFFFFFFFF)], [b"\x00"]],
    ids=["empty-list", "not-base64", "count-0", "count-max", "bytes"],
)
def test_corrupt_serato_grid_reads_as_no_grid(value: list) -> None:
    assert parse_serato_beatgrid({"SERATO_BEATGRID": value}) is None


def test_variable_track_bridges_two_fixed_tracks_eight_percent_apart() -> None:
    tracks = [track("/s", 100.0), track("/f", 108.0), track("/v", 104.0, variable=True)]

    result = recommend_playlist(tracks, "harmonic_journey", controls=DJControls(start_path="/s"))

    assert [item.path for item in result.ordered_tracks] == ["/s", "/v", "/f"]


@pytest.mark.parametrize(("bpm", "kept"), [(105.0, True), (106.0, False)])
def test_manual_prefix_check_gives_a_variable_pair_the_allowance(bpm: float, kept: bool) -> None:
    tracks = [track("/a", 100.0), track("/b", bpm, variable=True)]

    result = recommend_playlist(
        tracks,
        "harmonic_journey",
        controls=DJControls(manual_order_paths=["/a", "/b"]),
        arc_strategy="warmup",
    )

    assert (PREFIX_WARNING in result.warnings) is not kept
    assert [item.path for item in result.ordered_tracks] == (["/a", "/b"] if kept else [])
