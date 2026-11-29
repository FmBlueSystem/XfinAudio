"""Read-only decoding of Serato's own beatgrid to tell fixed from variable tempo.

Serato stores its beatgrid in the Vorbis comment ``SERATO_BEATGRID`` as base64
(padding usually stripped, lines wrapped). The decoded value is a small header,
the marker name ``Serato BeatGrid`` and a payload:

- 2 bytes version, 4 bytes big-endian marker count;
- ``count - 1`` non-terminal markers: float32 position (s), uint32 beats to the next;
- one terminal marker: float32 position (s), float32 BPM;
- 1 footer byte.

Each non-terminal marker opens a segment whose tempo is
``60 * beats / (next_position - position)``; the terminal marker's BPM is the
tempo of the last segment. A fixed-tempo grid has one marker, but Serato also
adds markers for small drifts, so a marker count above one is not enough: a grid
is **tempo variable** only when the spread of its segment tempos,
``(max - min) / median``, exceeds ``VARIABLE_TEMPO_SPREAD_PERCENT`` (2 %).
Measured on the real library (10 370 gridded FLAC files, 8 182 multi-marker):
see ``docs/bpm-variable-and-review.md``.

Only decoding happens here: no audio is read and nothing is written. ID3 files
keep the grid in a binary ``GEOB`` frame that the scanner summarizes without its
bytes, so for MP3/AIFF the grid is reported as missing.
"""

from __future__ import annotations

import base64
import binascii
import math
import struct
from collections.abc import Sequence
from statistics import median
from typing import Any

from pydantic import BaseModel, ConfigDict

SERATO_BEATGRID_TAG = "serato_beatgrid"
_MARKER = b"Serato BeatGrid\x00"
# Far above any real grid; a larger count is corruption, not a track.
_MAX_MARKERS = 10_000


class SeratoBeatgrid(BaseModel):
    """The two facts the app keeps from a Serato beatgrid."""

    model_config = ConfigDict(frozen=True)

    marker_count: int
    terminal_bpm: float | None
    # (max - min) / median of the segment tempos, in percent; None when the
    # segments are corrupt or degenerate (the tempo change is then unproven).
    spread_percent: float | None = None

    @property
    def is_variable_tempo(self) -> bool:
        """More than one marker and segment tempos really differ (spread above the threshold)."""
        return (
            self.marker_count > 1
            and self.spread_percent is not None
            and self.spread_percent > VARIABLE_TEMPO_SPREAD_PERCENT
        )


# Segment-tempo spread above which a multi-marker grid counts as variable.
# Chosen from the library measurement in docs/bpm-variable-and-review.md.
VARIABLE_TEMPO_SPREAD_PERCENT = 2.0


def segment_tempos(
    non_terminal: Sequence[tuple[float, int]], terminal: tuple[float, float]
) -> tuple[tuple[float, ...], float] | None:
    """Return the BPM of every grid segment and their spread in percent.

    ``non_terminal`` holds ``(position_s, beats_to_next)`` pairs and ``terminal``
    the ``(position_s, bpm)`` of the last marker, whose BPM is the last segment's.
    Non-increasing or non-finite positions, zero beats or a non-positive or
    non-finite BPM give ``None``; this never raises.
    """
    positions = [position for position, _ in non_terminal] + [terminal[0]]
    if not all(math.isfinite(position) for position in positions):
        return None
    if not math.isfinite(terminal[1]) or terminal[1] <= 0:
        return None
    bpms: list[float] = []
    for (position, beats), following in zip(non_terminal, positions[1:], strict=True):
        length = following - position
        if beats <= 0 or not length > 0:
            return None
        bpms.append(60.0 * beats / length)
    bpms.append(float(terminal[1]))
    if not all(math.isfinite(bpm) and bpm > 0 for bpm in bpms):
        return None
    return tuple(bpms), (max(bpms) - min(bpms)) / median(bpms) * 100.0


def parse_serato_beatgrid(raw_tags: dict[str, Any]) -> SeratoBeatgrid | None:
    """Return the decoded grid, or ``None`` when it is absent or unreadable."""
    value = _first_text(raw_tags)
    if value is None:
        return None
    compact = "".join(value.split())
    try:
        raw = base64.b64decode(compact + "=" * (-len(compact) % 4))
    except (ValueError, binascii.Error):
        return None
    index = raw.find(_MARKER)
    if index < 0:
        return None
    payload = raw[index + len(_MARKER) :]
    if len(payload) < 6:
        return None
    (count,) = struct.unpack(">I", payload[2:6])
    terminal = 6 + 8 * (count - 1)
    if not 1 <= count <= _MAX_MARKERS or len(payload) < terminal + 8:
        return None
    non_terminal = [struct.unpack(">fI", payload[6 + 8 * i : 14 + 8 * i]) for i in range(count - 1)]
    terminal_position, bpm = struct.unpack(">ff", payload[terminal : terminal + 8])
    segments = segment_tempos(non_terminal, (terminal_position, bpm))
    terminal_bpm = round(float(bpm), 3) if math.isfinite(bpm) else None
    if terminal_bpm is not None and terminal_bpm <= 0:
        # A corrupt tiny BPM rounds to 0.0, which TrackRecord.serato_bpm (gt=0) rejects.
        terminal_bpm = None
    return SeratoBeatgrid(
        marker_count=count,
        terminal_bpm=terminal_bpm,
        spread_percent=None if segments is None else segments[1],
    )


def _first_text(raw_tags: dict[str, Any]) -> str | None:
    for key, values in raw_tags.items():
        if key.casefold() != SERATO_BEATGRID_TAG:
            continue
        value = (values[0] if values else None) if isinstance(values, list | tuple) else values
        return value if isinstance(value, str) else None
    return None
