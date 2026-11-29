"""The set-wide BPM band shared by the generator and the readiness check.

Readiness flags «Rango de BPM» when a list spans more than
``MAX_SET_BPM_DRIFT_PERCENT`` after octave folding. The generator keeps an
anchored list inside the same band, so both read the folding and the limit
from here.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from collections.abc import Set as AbstractSet

from xfinaudio.library.models import TrackRecord
from xfinaudio.metadata.tempo import is_valid_bpm

# Overall BPM drift (T10): a list walked from 115.7 to 149.8 BPM (29 %) with
# every neighbour step under 5 %, so the adjacent check never saw it. 15 % is
# about one genre band (house 120-128, techno 125-140 spans ~12 %): a deliberate
# ramp inside a genre stays quiet, a drift into another genre's tempo is named.
MAX_SET_BPM_DRIFT_PERCENT = 15.0


def nearest_octave(bpm: float, reference: float) -> float:
    """``bpm`` times 2^k, k in -2..2, whichever lies closest (in ratio) to ``reference``."""
    return min((bpm * 2.0**k for k in range(-2, 3)), key=lambda candidate: abs(math.log(candidate / reference)))


def drift_percent(lowest: float, highest: float) -> float:
    """How far ``highest`` sits above ``lowest``, as readiness measures it."""
    # Multiply before dividing so a 100 → 115 walk reads exactly 15 %, not 15.000000000000002.
    return (highest - lowest) * 100 / lowest


def exceeds_set_drift(drift: float) -> bool:
    """Whether readiness flags «Rango de BPM» for a list that spans ``drift`` percent."""
    return drift > MAX_SET_BPM_DRIFT_PERCENT


def set_bpm_span(tracks: Sequence[TrackRecord]) -> tuple[float, float] | None:
    """The slowest and fastest folded tempo of a list, as readiness measures «Rango de BPM».

    Half, double and quarter tempos fold onto the octave nearest the list's median
    tempo. ``None`` when fewer than two tracks carry a valid tempo.
    """
    bpms = [float(track.bpm or 0.0) for track in tracks if is_valid_bpm(track.bpm)]
    if len(bpms) < 2:
        return None
    reference = sorted(bpms)[len(bpms) // 2]
    folded = [nearest_octave(bpm, reference) for bpm in bpms]
    return min(folded), max(folded)


def set_drift(tracks: Sequence[TrackRecord]) -> float:
    """The list's «Rango de BPM» spread in percent; ``0.0`` when there is nothing to measure."""
    span = set_bpm_span(tracks)
    return 0.0 if span is None else drift_percent(*span)


def anchored_band(
    tracks: Sequence[TrackRecord], anchor_bpm: float, keep_paths: AbstractSet[str] = frozenset()
) -> list[TrackRecord]:
    """Keep the tracks that fit one band of ``MAX_SET_BPM_DRIFT_PERCENT`` around the anchor's tempo.

    Each tempo is folded onto the anchor's octave first, as readiness folds onto
    the set's median, so a half-time track at 60 counts as 120. The band always
    contains the anchor; of the windows that do, the one holding the most
    tracks wins, and a tie goes to the window centred closest on the anchor.
    Tracks without a valid tempo, and ``keep_paths``, always stay: the first are
    not readiness's to measure, the second are the DJ's.
    """
    if not is_valid_bpm(anchor_bpm):
        return list(tracks)
    folded = {
        track.path: nearest_octave(float(track.bpm), anchor_bpm)
        for track in tracks
        if track.bpm is not None and is_valid_bpm(track.bpm)
    }
    # A window opens at a folded tempo at or below the anchor, close enough that
    # the anchor still fits inside it.
    starts = {anchor_bpm} | {
        bpm
        for bpm in folded.values()
        if bpm <= anchor_bpm and drift_percent(bpm, anchor_bpm) <= MAX_SET_BPM_DRIFT_PERCENT
    }

    def inside(low: float, bpm: float) -> bool:
        return bpm >= low and drift_percent(low, bpm) <= MAX_SET_BPM_DRIFT_PERCENT

    ordered = sorted(folded.values())

    def members(low: float) -> int:
        # ``inside`` is monotone over the sorted tempos above ``low``, so two
        # bisections count the window without scanning the pool per start.
        first = bisect_left(ordered, low)
        return bisect_right(ordered, False, lo=first, key=lambda bpm: not inside(low, bpm)) - first

    def off_centre(low: float) -> float:
        return abs(math.log(low * math.sqrt(1 + MAX_SET_BPM_DRIFT_PERCENT / 100) / anchor_bpm))

    low = min(starts, key=lambda start: (-members(start), off_centre(start), start))
    return [
        track
        for track in tracks
        if track.path in keep_paths or track.path not in folded or inside(low, folded[track.path])
    ]
