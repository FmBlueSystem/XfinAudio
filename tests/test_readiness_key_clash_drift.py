"""«Compatibilidad armónica» and «Rango de BPM»: what the cycle test T10 found readiness missed.

A list had 7 Camelot clashes and drifted from 115.7 to 149.8 BPM with every
neighbour step under 5 %. Both are review warnings only: they never block export.
"""

from __future__ import annotations

from xfinaudio.audio.key_estimate import KeyEstimate, KeyGuess
from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.dj_readiness import DjReadinessCheck, build_dj_readiness_report
from xfinaudio.quality.recommendation_quality import build_quality_report
from xfinaudio.recommendation.playlist_service import PlaylistRecommendation
from xfinaudio.recommendation.scoring import score_transition
from xfinaudio.recommendation.strategies import default_strategy_registry

CLASH = "Compatibilidad armónica"
DRIFT = "Rango de BPM"


def _track(title: str, key: str = "8A", bpm: float = 124.0, *, estimate: KeyEstimate | None = None) -> TrackRecord:
    return TrackRecord(
        path=f"/m/{title}.flac",
        title=title,
        artist="Artist",
        bpm=bpm,
        camelot_key=key,
        energy_level=5,
        genre="House",
        duration=360.0,
        metadata_status="complete",
        key_estimate=estimate,
    )


def _check(tracks: list[TrackRecord], label: str) -> DjReadinessCheck:
    transitions = [score_transition(left, right) for left, right in zip(tracks, tracks[1:], strict=False)]
    recommendation = PlaylistRecommendation(
        ordered_tracks=tracks,
        transition_scores=transitions,
        strategy=default_strategy_registry().get("build"),
        warnings=[],
        applied_controls={},
        optimizer="manual-test",
        total_score=sum(score.total_score for score in transitions),
    )
    report = build_dj_readiness_report(recommendation, build_quality_report(recommendation))
    assert report.status != "blocked"
    return next(check for check in report.checks if check.label == label)


def test_key_clashes_name_each_pair_and_need_review() -> None:
    tracks = [_track("Billie Jean", "11A"), _track("Love House", "2A"), _track("Close", "2A"), _track("Far", "7B")]

    check = _check(tracks, CLASH)

    assert check.status == "needs_review"
    assert check.detail == (
        "2 transiciones con tonalidades que no combinan: "
        "Billie Jean (11A) → Love House (2A) y Close (2A) → Far (7B) — "
        "exportación permitida; revisa esas mezclas antes de tocar en directo"
    )


def test_more_than_five_clashes_show_five_and_the_rest_as_more() -> None:
    keys = ["1A", "7A", "1A", "7A", "1A", "7A", "1A", "7A"]
    tracks = [_track(f"T{n}", key) for n, key in enumerate(keys)]

    check = _check(tracks, CLASH)

    assert check.status == "needs_review"
    assert check.detail.startswith("7 transiciones con tonalidades que no combinan: T0 (1A) → T1 (7A), ")
    assert "T4 (1A) → T5 (7A) y 2 más — " in check.detail
    assert "T5 (7A) → T6" not in check.detail


def test_one_clash_uses_the_singular() -> None:
    check = _check([_track("A", "8A"), _track("B", "3B")], CLASH)

    assert check.detail.startswith("1 transición con tonalidades que no combinan: A (8A) → B (3B) — ")


def test_compatible_keys_are_ready() -> None:
    # Same key, ±1, relative and the +2 energy boost all score above zero.
    tracks = [_track("A", "8A"), _track("B", "9A"), _track("C", "9B"), _track("D", "11B")]

    check = _check(tracks, CLASH)

    assert check.status == "ready"
    assert check.detail == "Todas las transiciones tienen tonalidades que combinan"


def test_a_doubtful_key_is_named_as_doubtful_and_still_needs_review() -> None:
    doubt = KeyEstimate(edma=KeyGuess(camelot="3A", strength=0.6), bgate=KeyGuess(camelot="3A", strength=0.5))
    tracks = [_track("Billie Jean", "11A"), _track("Love House", "2A", estimate=doubt)]

    check = _check(tracks, CLASH)

    assert check.status == "needs_review"
    assert check.detail == (
        "1 transición con tonalidades que no combinan: "
        "Billie Jean (11A) → Love House (2A, dudosa: otro detector dice 3A) — "
        "1 con tonalidad dudosa, puede que sí combine; "
        "exportación permitida; revisa esas mezclas antes de tocar en directo"
    )


def test_a_slow_drift_with_small_steps_needs_review() -> None:
    bpms = [115.7, 120.0, 124.5, 129.0, 133.5, 138.0, 142.5, 147.0, 149.8]
    tracks = [_track(f"T{n}", bpm=bpm) for n, bpm in enumerate(bpms)]

    check = _check(tracks, DRIFT)

    assert check.status == "needs_review"
    assert check.detail == (
        "El BPM se aleja un 29 % a lo largo del set (de 115.7 a 149.8), por encima del 15 % — "
        "exportación permitida; revisa si quieres ese cambio de tempo"
    )


def test_a_drift_under_the_line_is_ready() -> None:
    tracks = [_track(f"T{n}", bpm=bpm) for n, bpm in enumerate([120.0, 124.0, 128.0, 132.0, 137.0])]

    check = _check(tracks, DRIFT)

    assert check.status == "ready"
    assert check.detail == "El BPM varía un 14 % a lo largo del set (de 120.0 a 137.0), dentro del 15 %"


def test_half_and_double_tempos_fold_before_measuring_the_drift() -> None:
    tracks = [_track("A", bpm=124.0), _track("Half", bpm=63.0), _track("B", bpm=126.0), _track("Double", bpm=250.0)]

    check = _check(tracks, DRIFT)

    assert check.status == "ready"
    assert check.detail == "El BPM varía un 2 % a lo largo del set (de 124.0 a 126.0), dentro del 15 %"
