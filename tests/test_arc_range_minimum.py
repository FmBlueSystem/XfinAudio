"""T10/L32: the arc bonus is normalised over at least three energy levels.

A domain spanning one level (E7-E8) made each E8 slot worth the full arc weight
more than an E7 slot, far more than a key clash costs, so the optimizer chained
clashing E8 tracks. These tests drive the public entry points.
"""

from __future__ import annotations

from tests.fixtures import fixed_tempo_library
from tests.fixtures.energy_pool_library import ramp_library
from tests.fixtures.narrow_energy_library import GENRE, OPENING, narrow_library
from xfinaudio.headless.prep import generate_plan
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.optimizer import recommend_sequence
from xfinaudio.recommendation.playlist_service import recommend_playlist
from xfinaudio.recommendation.prep_copilot import DJSetIntent

# Observed on main 0145619 for the narrow fixture, balanced variant: 6 key
# clashes (harmonic component 0.0) and a mean transition of 0.7858.
BASELINE_MEAN_TRANSITION = 0.7858

RAMP_OPENING = "/lib/ramp-opening.flac"

# Wide-domain (E3-E8) outputs captured on main 0145619. A domain that already
# spans three or more levels must keep these orders and totals exactly.
WIDE_PLAYLIST_GOLDEN: dict[str, tuple[str, float]] = {
    "peak_time": (
        "opening e7-04 e7-10 e7-16 e7-22 e7-28 e8-05 e8-11 e8-17 e8-23 e8-29 e8-35 e8-41 e8-47 e8-53 e8-59",
        13.01538,
    ),
    "warmup": (
        "opening e4-01 e4-07 e4-13 e5-02 e5-08 e5-14 e6-03 e6-09 e6-15 e7-04 e7-10 e7-16 e7-22 e7-28 e8-05",
        12.853844,
    ),
    "build": (
        "opening e4-01 e4-07 e4-13 e5-02 e5-08 e5-14 e6-03 e6-09 e6-15 e7-04 e7-10 e7-16 e7-22 e7-28 e8-05",
        12.853844,
    ),
    "harmonic_journey": (
        "opening e4-01 e4-07 e4-13 e4-19 e5-02 e5-08 e5-14 e5-20 e6-03 e6-09 e6-15 e6-21 e6-27 e5-26 e5-32",
        12.992305,
    ),
    "chill": (
        "opening e4-01 e4-07 e4-13 e4-19 e4-25 e4-31 e4-37 e4-43 e4-49 e4-55 e5-02 e5-08 e5-14 e5-20 e5-26",
        13.084611,
    ),
    "same_energy": (
        "opening e4-01 e4-07 e4-13 e4-19 e4-25 e4-31 e4-37 e4-43 e4-49 e4-55 e3-00 e3-06 e3-12 e3-18 e3-24",
        13.176919,
    ),
}
WIDE_EXACT_GOLDEN: dict[str, tuple[str, float]] = {
    "peak_time": ("opening e5-02 e5-08 e6-09 e7-04 e7-10 e8-05 e8-11 e6-03 e4-07 e4-01 e3-06 e3-00", 10.783539),
    "warmup": ("opening e3-06 e3-00 e4-01 e4-07 e5-02 e5-08 e6-03 e6-09 e7-04 e7-10 e8-05 e8-11", 10.962072),
}


def _short(tracks: list[TrackRecord]) -> str:
    return " ".join(track.path.rsplit("/", 1)[1].removesuffix(".flac").removeprefix("ramp-") for track in tracks)


def _peak_plan():
    intent = DJSetIntent(
        name="Peak",
        strategy="peak_time",
        slot_role="peak_time",
        target_track_count=20,
        start_path=OPENING,
        genre_focus=GENRE,
    )
    return generate_plan(narrow_library(), intent, lambda _stage: None)


def _narrow(arc: str, count: int = 20) -> list[int]:
    result = recommend_playlist(
        narrow_library(),
        "harmonic_journey",
        controls=DJControls(start_path=OPENING),
        arc_strategy=arc,
        target_count=count,
    )
    return [track.energy_level or 0 for track in result.ordered_tracks]


def test_narrow_peak_time_prefers_compatible_keys_over_one_more_energy_level() -> None:
    plan = _peak_plan()

    for variant in plan.variants:
        scores = variant.recommendation.transition_scores
        assert len(variant.recommendation.ordered_tracks) == 20
        clashes = sum(score.component_scores["harmonic"] == 0.0 for score in scores)
        mean = sum(score.total_score for score in scores) / len(scores)
        assert clashes <= 1, (variant.name, clashes)
        assert mean > BASELINE_MEAN_TRANSITION, (variant.name, mean)


def test_narrow_peak_time_still_reaches_the_higher_level() -> None:
    energies = [track.energy_level for track in _peak_plan().variants[1].recommendation.ordered_tracks]

    assert 8 in energies, energies


def test_narrow_warmup_still_climbs() -> None:
    energies = _narrow("warmup")

    assert sum(energies[-5:]) / 5 > sum(energies[:5]) / 5, energies


def test_fixed_tempo_e5_e7_warmup_still_climbs() -> None:
    # The E5-E7 domain (span 2) is widened by the 3-level minimum, which re-pinned
    # this case's golden; the shape must still rise.
    by_path = {track.path: track for track in fixed_tempo_library.library()}
    paths = fixed_tempo_library.generated_lists()["same_energy|None|8|warmup"]
    energies = [by_path[path].energy_level or 0 for path in paths]

    assert len(energies) == 8
    assert sum(energies[-4:]) / 4 > sum(energies[:4]) / 4, energies


def test_narrow_chill_and_flat_shapes_stay_low() -> None:
    for arc in ("chill", "same_energy"):
        energies = _narrow(arc)
        assert sum(level == 7 for level in energies) >= 15, (arc, energies)


def test_wide_domain_playlists_are_unchanged() -> None:
    for arc, (paths, total) in WIDE_PLAYLIST_GOLDEN.items():
        result = recommend_playlist(
            ramp_library(),
            "harmonic_journey",
            controls=DJControls(start_path=RAMP_OPENING),
            arc_strategy=arc,
            target_count=16,
        )
        assert (_short(result.ordered_tracks), result.total_score) == (paths, total), arc


def test_wide_domain_exact_matrix_path_is_unchanged() -> None:
    tracks = ramp_library()[:13]
    for arc, (paths, total) in WIDE_EXACT_GOLDEN.items():
        result = recommend_sequence(tracks, start_path=RAMP_OPENING, arc_strategy=arc, arc_length=13)
        assert result.optimizer == "exact"
        assert (_short(result.ordered_tracks), result.total_score) == (paths, total), arc
