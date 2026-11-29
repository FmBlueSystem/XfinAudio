"""T14: the opening anchors a 15 % BPM band, and a key clash costs more than one arc slot.

Readiness flags «Rango de BPM» when a list spans more than 15 % after octave
folding, but the generator only checked neighbours, so an arc could walk a list
from 120 to 150 BPM in small steps. And the arc bonus could still buy a key
clash when the bonus was worth more than the clash cost the transition score.
"""

from __future__ import annotations

import hashlib

from tests.fixtures.bpm_anchor_library import BAND_OPENING, CLASH_OPENING, band_library, clash_pool
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.bpm_band import MAX_SET_BPM_DRIFT_PERCENT, nearest_octave
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.optimizer import recommend_sequence
from xfinaudio.recommendation.playlist_service import recommend_playlist

# Captured before T14 on 6b37de5: with no opening, the band never applies.
NO_ANCHOR_GOLDEN = {
    12: "c41019cc09aea01c4a2d19581e0567c85acf695c7b1b5fdfe72b00fd1418b144",
    20: "09938096a779e3f407befc32fb514c1e31c1878873a3f0fb65b523db247b3430",
}


def _drift(tracks: list[TrackRecord]) -> float:
    bpms = [float(track.bpm or 0.0) for track in tracks]
    reference = sorted(bpms)[len(bpms) // 2]
    folded = [nearest_octave(bpm, reference) for bpm in bpms]
    return (max(folded) - min(folded)) * 100 / min(folded)


def _anchored(library: list[TrackRecord], count: int):
    return recommend_playlist(
        library,
        "harmonic_journey",
        controls=DJControls(start_path=BAND_OPENING, manual_order_paths=[BAND_OPENING]),
        arc_strategy="peak_time",
        target_count=count,
    )


def test_opening_at_120_keeps_the_list_inside_the_band() -> None:
    result = _anchored(band_library(), 20)

    assert len(result.ordered_tracks) == 20
    assert result.ordered_tracks[0].path == BAND_OPENING
    assert _drift(result.ordered_tracks) <= MAX_SET_BPM_DRIFT_PERCENT, [t.bpm for t in result.ordered_tracks]


def test_small_band_pool_falls_back_and_keeps_the_full_length() -> None:
    # Twelve tracks sit near the opening: with the bridge the band holds 17, not 20.
    result = _anchored(band_library(near_count=12), 20)

    assert len(result.ordered_tracks) == 20
    assert not any("shortfall" in warning for warning in result.warnings), result.warnings


def test_without_an_anchor_the_output_is_byte_identical() -> None:
    for count, digest in NO_ANCHOR_GOLDEN.items():
        result = recommend_playlist(band_library(), "harmonic_journey", arc_strategy="peak_time", target_count=count)
        assert hashlib.sha256(result.model_dump_json().encode()).hexdigest() == digest, count


def _sequence(pool: list[TrackRecord], length: int, **kwargs):
    return recommend_sequence(
        pool,
        start_path=CLASH_OPENING,
        arc_strategy="peak_time",
        arc_length=length,
        target_length=length,
        max_bpm_difference_percent=3.0,
        **kwargs,
    )


def _clashes(result) -> int:
    return sum(score.component_scores.get("harmonic") == 0.0 for score in result.transition_scores)


def test_compatible_e7_beats_clashing_e8_even_when_one_level_is_worth_the_full_slot() -> None:
    # Weight 3 over a three-level scale makes one level worth 1.0 per slot, the
    # pre-2.47 condition that chained clashing E8 tracks.
    pool = clash_pool(opening_energy=7, low_energy=7, compatible_energy=7, clash_energy=8)

    result = _sequence(pool, 3, arc_weight=3.0)

    assert len(result.ordered_tracks) == 3
    assert "/clash/clashing.flac" not in [track.path for track in result.ordered_tracks]
    assert _clashes(result) == 0


def test_default_weight_never_buys_a_clash_with_arc_gain() -> None:
    pool = clash_pool(opening_energy=6, low_energy=5, compatible_energy=7, clash_energy=8)

    result = _sequence(pool, 4)

    assert len(result.ordered_tracks) == 4
    assert _clashes(result) == 0, [track.path for track in result.ordered_tracks]


def test_a_clash_is_still_allowed_when_nothing_compatible_exists() -> None:
    pool = clash_pool(opening_energy=7, low_energy=7, compatible_energy=7, clash_energy=8)
    pool = [pool[0], pool[4]]  # the opening and the clashing track only

    result = _sequence(pool, 2)

    assert [track.path for track in result.ordered_tracks] == [CLASH_OPENING, "/clash/clashing.flac"]
    assert _clashes(result) == 1
