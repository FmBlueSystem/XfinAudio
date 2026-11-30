"""Verifier probes for T14: band folding edges, fallback length, and the clash charge's scope."""

from __future__ import annotations

from tests.fixtures.bpm_anchor_library import BAND_OPENING, CLASH_OPENING, band_library, clash_pool
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.bpm_band import anchored_band, nearest_octave
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.optimizer import recommend_sequence
from xfinaudio.recommendation.playlist_service import recommend_playlist
from xfinaudio.recommendation.scoring import score_transition


def _t(
    path: str,
    bpm: float | None,
    *,
    energy: int = 6,
    key: str = "8A",
    duration: float | None = 300.0,
    variable: bool = False,
) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=path,
        artist=f"a{path}",
        bpm=bpm,
        camelot_key=key,
        energy_level=energy,
        genre="Pop",
        tags=["pop"],
        duration=duration,
        metadata_status="complete",
        tempo_variable=variable,
        tempo_marker_count=3 if variable else 1,
    )


def test_folding_half_double_and_triplet_tempos() -> None:
    assert nearest_octave(60.0, 120.0) == 120.0
    assert nearest_octave(240.0, 120.0) == 120.0
    assert nearest_octave(180.0, 120.0) == 90.0  # never folded into the band
    assert nearest_octave(120.0, 60.0) == 60.0
    assert nearest_octave(170.0, 85.0) == 85.0


def test_band_edges_are_inclusive_at_exactly_fifteen_percent() -> None:
    pool = [_t("/a", 120.0), _t("/edge", 138.0), _t("/over", 138.0001), _t("/half", 69.0), _t("/nobpm", None)]
    kept = {track.path for track in anchored_band(pool, 120.0)}
    assert kept == {"/a", "/edge", "/half", "/nobpm"}


def test_keep_paths_survive_outside_the_band() -> None:
    kept = {t.path for t in anchored_band([_t("/a", 120.0), _t("/far", 160.0)], 120.0, keep_paths={"/far"})}
    assert kept == {"/a", "/far"}


def _variable_ladder() -> list[TrackRecord]:
    # Three tracks fit the band; the rest climbs out of it in 4.9 % variable-tempo steps.
    return [_t("/a", 120.0, energy=5)] + [
        _t(
            f"/v{k:02d}",
            round(120 * 1.049**k, 2),
            energy=min(9, 5 + k // 4),
            key=["8A", "9A", "8B", "7A"][k % 4],
            variable=True,
        )
        for k in range(1, 26)
    ]


def test_band_holding_three_of_twenty_falls_back_to_the_full_list() -> None:
    for strategy, arc in [("harmonic_journey", "peak_time"), ("harmonic_journey", None), ("same_genre", None)]:
        kwargs = {
            "controls": DJControls(start_path="/a", manual_order_paths=["/a"]),
            "arc_strategy": arc,
            "target_count": 20,
        }
        banded = recommend_playlist(_variable_ladder(), strategy, **kwargs)
        unbanded = recommend_playlist(_variable_ladder(), strategy, anchor_bpm_band=False, **kwargs)
        assert len(banded.ordered_tracks) >= len(unbanded.ordered_tracks), strategy


def test_unknown_duration_inside_the_band_still_falls_back() -> None:
    # One in-band track has no duration, so the engine says "Duration is unknown" instead of
    # "Duration shortfall"; the band must still never cost the DJ a track.
    lib = (
        [_t("/a", 120.0, energy=5), _t("/n0", 120.5, duration=None), _t("/n1", 121.0)]
        + [_t(f"/b{k}", round(121 * 1.0198**k, 2)) for k in range(1, 7)]
        + [
            _t(f"/c{k:02d}", round(139 * 1.012**k, 2), energy=min(9, 5 + k // 3), key=["8A", "9A", "8B", "7A"][k % 4])
            for k in range(30)
        ]
    )
    kwargs = {
        "controls": DJControls(start_path="/a", manual_order_paths=["/a"]),
        "arc_strategy": "peak_time",
        "target_duration_minutes": 40,
        "played_seconds_per_track": 120,
    }
    banded = recommend_playlist(lib, "harmonic_journey", **kwargs)
    unbanded = recommend_playlist(lib, "harmonic_journey", anchor_bpm_band=False, **kwargs)
    assert len(banded.ordered_tracks) >= len(unbanded.ordered_tracks), (
        len(banded.ordered_tracks),
        len(unbanded.ordered_tracks),
    )


def test_unsized_anchored_request_ignores_the_band() -> None:
    controls = DJControls(start_path=BAND_OPENING, manual_order_paths=[BAND_OPENING])
    on = recommend_playlist(band_library(), "harmonic_journey", controls=controls, arc_strategy="peak_time")
    off = recommend_playlist(
        band_library(), "harmonic_journey", controls=controls, arc_strategy="peak_time", anchor_bpm_band=False
    )
    assert on.model_dump_json() == off.model_dump_json()


def test_clash_charge_needs_an_arc() -> None:
    pool = clash_pool(opening_energy=6, low_energy=5, compatible_energy=7, clash_energy=8)
    plain = recommend_sequence(pool, start_path=CLASH_OPENING)
    weightless = recommend_sequence(
        pool, start_path=CLASH_OPENING, arc_strategy="peak_time", arc_weight=0.0, arc_length=6
    )
    assert [t.path for t in plain.ordered_tracks] == [t.path for t in weightless.ordered_tracks]


def test_reported_scores_never_include_the_charge() -> None:
    pool = clash_pool(opening_energy=7, low_energy=7, compatible_energy=7, clash_energy=8)
    result = recommend_sequence(
        [pool[0], pool[4]],
        start_path=CLASH_OPENING,
        arc_strategy="peak_time",
        arc_length=2,
        target_length=2,
        max_bpm_difference_percent=3.0,
    )
    fresh = score_transition(result.ordered_tracks[0], result.ordered_tracks[1])
    assert result.transition_scores[0].total_score == fresh.total_score >= 0.0
