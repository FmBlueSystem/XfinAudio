"""Read-only decoding of Serato's own beatgrid to tell fixed from variable tempo.

Serato stores its beatgrid in the Vorbis comment ``SERATO_BEATGRID`` as base64
(padding usually stripped, lines wrapped). The decoded value is a small header,
the marker name ``Serato BeatGrid`` and a payload:

- 2 bytes version, 4 bytes big-endian marker count;
- ``count - 1`` non-terminal markers: float32 position (s), uint32 beats to the next;
- one terminal marker: float32 position (s), float32 BPM;
- 1 footer byte.

A fixed-tempo grid has one marker. Serato adds a marker for each tempo change,
so more than one marker means the grid's single terminal BPM does not describe
the whole track (measured on the real library: Mixed In Key and Serato agree on
98.6 % of single-marker grids and 88.7 % of multi-marker ones).

Only decoding happens here: no audio is read and nothing is written. ID3 files
keep the grid in a binary ``GEOB`` frame that the scanner summarizes without its
bytes, so for MP3/AIFF the grid is reported as missing.
"""

from __future__ import annotations

import base64
import binascii
import math
import struct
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

    @property
    def is_variable_tempo(self) -> bool:
        """More than one marker: the tempo changes inside the track."""
        return self.marker_count > 1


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
    (bpm,) = struct.unpack(">f", payload[terminal + 4 : terminal + 8])
    terminal_bpm = round(float(bpm), 3) if math.isfinite(bpm) else None
    if terminal_bpm is not None and terminal_bpm <= 0:
        # A corrupt tiny BPM rounds to 0.0, which TrackRecord.serato_bpm (gt=0) rejects.
        terminal_bpm = None
    return SeratoBeatgrid(marker_count=count, terminal_bpm=terminal_bpm)


def _first_text(raw_tags: dict[str, Any]) -> str | None:
    for key, values in raw_tags.items():
        if key.casefold() != SERATO_BEATGRID_TAG:
            continue
        value = (values[0] if values else None) if isinstance(values, list | tuple) else values
        return value if isinstance(value, str) else None
    return None
