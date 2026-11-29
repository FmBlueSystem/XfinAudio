"""Segment tempos of a Serato beatgrid decide «BPM variable» (S3 refinement, log L30).

Serato adds a marker even for a small drift, so a marker count above one is not
enough: a grid is tempo variable only when its segment tempos really differ,
spread = (max - min) / median of the segment BPMs above
``VARIABLE_TEMPO_SPREAD_PERCENT``.
"""

from __future__ import annotations

import base64
import math
import struct
from pathlib import Path

import pytest

from xfinaudio.library.models import TrackRecord
from xfinaudio.library.scan_service import scan_folder
from xfinaudio.metadata.serato_beatgrid import (
    VARIABLE_TEMPO_SPREAD_PERCENT,
    parse_serato_beatgrid,
    segment_tempos,
)

BEATS = 32


def grid_markers(bpms: list[float], *, start: float = 0.05) -> tuple[list[tuple[float, int]], tuple[float, float]]:
    """Markers whose segments play ``bpms`` in order; the last BPM is the terminal one."""
    position, non_terminal = start, []
    for bpm in bpms[:-1]:
        non_terminal.append((position, BEATS))
        position += 60.0 * BEATS / bpm
    return non_terminal, (position, bpms[-1])


def encode(non_terminal: list[tuple[float, int]], terminal: tuple[float, float]) -> str:
    payload = b"\x01\x00" + struct.pack(">I", len(non_terminal) + 1)
    for position, beats in non_terminal:
        payload += struct.pack(">fI", position, beats)
    payload += struct.pack(">ff", *terminal) + b"\x00"
    raw = b"application/octet-stream\x00\x00Serato BeatGrid\x00" + payload
    return base64.b64encode(raw).decode().rstrip("=")


def scan_one(grid: str) -> TrackRecord:
    tags = {"title": ["Grid"], "bpm": ["120.00"], "initialkey": ["8A"], "energylevel": ["6"], "SERATO_BEATGRID": [grid]}
    return scan_folder(
        Path("/fixture"),
        list_paths=lambda _: [Path("/fixture/grid.flac")],
        read_tags=lambda _: dict(tags),
        resolve_spectral_profiles=False,
    )[0]


def bpms_with_spread(spread_percent: float) -> list[float]:
    """Three segments, median 120, (max - min) / 120 = ``spread_percent``."""
    half = 120.0 * spread_percent / 200.0
    return [120.0 - half, 120.0, 120.0 + half]


def test_threshold_is_the_measured_two_percent() -> None:
    assert VARIABLE_TEMPO_SPREAD_PERCENT == 2.0


def test_segment_tempos_returns_each_segment_bpm_and_the_spread() -> None:
    result = segment_tempos(*grid_markers([118.0, 120.0, 124.0]))

    assert result is not None
    bpms, spread = result
    assert [round(b, 2) for b in bpms] == [118.0, 120.0, 124.0]
    assert spread == pytest.approx(5.0, abs=0.01)


def test_multi_marker_grid_with_tiny_drift_is_not_variable() -> None:
    record = scan_one(encode(*grid_markers([120.0, 120.2, 120.1, 120.3])))

    assert record.tempo_marker_count == 4
    assert record.tempo_variable is False
    assert record.serato_bpm == 120.3


def test_grid_with_a_real_tempo_change_is_variable() -> None:
    record = scan_one(encode(*grid_markers([110.0, 120.0, 126.0])))

    assert (record.tempo_marker_count, record.tempo_variable) == (3, True)


def test_spread_exactly_at_the_threshold_is_not_variable() -> None:
    """Exact boundary through the model; the float32 grid only approximates it."""
    from xfinaudio.metadata.serato_beatgrid import SeratoBeatgrid

    at = SeratoBeatgrid(marker_count=3, terminal_bpm=121.2, spread_percent=VARIABLE_TEMPO_SPREAD_PERCENT)
    above = at.model_copy(update={"spread_percent": VARIABLE_TEMPO_SPREAD_PERCENT + 0.001})

    assert at.is_variable_tempo is False
    assert above.is_variable_tempo is True


@pytest.mark.parametrize(("spread", "variable"), [(1.9, False), (2.1, True)])
def test_spread_either_side_of_the_threshold_through_a_real_grid(spread: float, variable: bool) -> None:
    assert scan_one(encode(*grid_markers(bpms_with_spread(spread)))).tempo_variable is variable


@pytest.mark.parametrize(
    ("non_terminal", "terminal"),
    [
        ([(10.0, 32), (5.0, 32)], (20.0, 120.0)),  # positions go backwards
        ([(0.0, 32)], (0.0, 120.0)),  # zero-length segment
        ([(0.0, 0)], (16.0, 120.0)),  # zero beats
        ([(math.nan, 32)], (16.0, 120.0)),  # NaN position
        ([(0.0, 32)], (16.0, math.nan)),  # NaN terminal BPM
        ([(0.0, 32)], (math.inf, 120.0)),  # infinite position
        ([(0.0, 32)], (16.0, 0.0)),  # non-positive terminal BPM
    ],
)
def test_degenerate_segments_give_none_never_an_exception(
    non_terminal: list[tuple[float, int]], terminal: tuple[float, float]
) -> None:
    assert segment_tempos(non_terminal, terminal) is None


def test_degenerate_multi_marker_grid_keeps_its_count_but_is_not_variable() -> None:
    record = scan_one(encode([(10.0, 32), (5.0, 32)], (20.0, 120.0)))

    assert (record.tempo_marker_count, record.tempo_variable, record.serato_bpm) == (3, False, 120.0)


def test_single_marker_grid_is_unchanged() -> None:
    grid = parse_serato_beatgrid({"SERATO_BEATGRID": [encode([], (0.05, 120.5))]})

    assert grid is not None
    assert (grid.marker_count, grid.terminal_bpm, grid.spread_percent, grid.is_variable_tempo) == (1, 120.5, 0.0, False)
    assert segment_tempos([], (0.05, 120.5)) == ((120.5,), 0.0)


def test_exact_two_percent_through_segment_tempos_is_not_variable() -> None:
    from xfinaudio.metadata.serato_beatgrid import SeratoBeatgrid

    result = segment_tempos([(0.0, 99), (60.0, 100)], (120.0, 101.0))
    assert result == ((99.0, 100.0, 101.0), 2.0)
    assert result is not None
    assert SeratoBeatgrid(marker_count=3, terminal_bpm=101.0, spread_percent=result[1]).is_variable_tempo is False


def test_terminal_bpm_is_the_last_segment() -> None:
    grid = parse_serato_beatgrid({"SERATO_BEATGRID": [encode([(0.0, 32), (16.0, 32)], (32.0, 126.0))]})
    assert grid is not None and grid.spread_percent == pytest.approx(5.0) and grid.is_variable_tempo


def test_two_segment_spread_uses_the_mean_as_median() -> None:
    assert segment_tempos([(0.0, 100)], (60.0, 110.0)) == ((100.0, 110.0), pytest.approx(10 / 105 * 100))
