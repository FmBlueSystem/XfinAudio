"""«Avisos de transición» counts track properties once per track (T4/S5).

A variable-tempo or doubtful-key track appears on both sides of its neighbouring
transitions, so the per-pair scorer emits its warning twice. The readiness check
must count those per track; genuine per-transition warnings still count per pair.
"""

from __future__ import annotations

from pathlib import Path

from xfinaudio.audio.key_estimate import KeyEstimate, KeyGuess
from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.dj_readiness import DjReadinessCheck, build_dj_readiness_report
from xfinaudio.quality.recommendation_quality import build_quality_report
from xfinaudio.recommendation.playlist_service import PlaylistRecommendation
from xfinaudio.recommendation.scoring import score_transition
from xfinaudio.recommendation.strategies import default_strategy_registry


def _track(
    path: str,
    *,
    bpm: float = 120.0,
    key: str = "8A",
    genre: str = "House",
    tags: tuple[str, ...] = ("Peak",),
    tempo_variable: bool = False,
    key_estimate: KeyEstimate | None = None,
) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=Path(path).stem,
        artist="Artist",
        bpm=bpm,
        camelot_key=key,
        energy_level=5,
        genre=genre,
        tags=list(tags),
        metadata_status="complete",
        tempo_variable=tempo_variable,
        key_estimate=key_estimate,
    )


def _check(tracks: list[TrackRecord], *, list_warnings: tuple[str, ...] = ()) -> DjReadinessCheck:
    transitions = [score_transition(left, right) for left, right in zip(tracks, tracks[1:], strict=False)]
    recommendation = PlaylistRecommendation(
        ordered_tracks=tracks,
        transition_scores=transitions,
        strategy=default_strategy_registry().get("build"),
        warnings=list(list_warnings),
        applied_controls={},
        optimizer="manual-test",
        total_score=sum(score.total_score for score in transitions),
    )
    report = build_dj_readiness_report(recommendation, build_quality_report(recommendation))
    assert all(check.status != "blocked" for check in report.checks if check.label == "Avisos de transición")
    return next(check for check in report.checks if check.label == "Avisos de transición")


def _doubtful() -> KeyEstimate:
    return KeyEstimate(edma=KeyGuess(camelot="3B", strength=0.8), bgate=KeyGuess(camelot="3B", strength=0.7))


def test_five_variable_tempo_tracks_count_five_not_ten() -> None:
    tracks = [_track(f"/m/{index:02d}.flac", tempo_variable=index % 4 == 1) for index in range(20)]
    assert sum(track.tempo_variable for track in tracks) == 5

    check = _check(tracks)

    assert check.status == "needs_review"
    assert check.detail == "5 pista(s) con tempo variable requieren revisión del DJ antes de exportar"


def test_mixed_per_pair_and_per_track_warnings_show_the_breakdown() -> None:
    tracks = [
        _track("/m/a.flac", tempo_variable=True),
        _track("/m/b.flac", genre="Rock", tags=("Guitar",)),
        _track("/m/c.flac"),
        _track("/m/d.flac", tempo_variable=True),
    ]

    check = _check(tracks, list_warnings=("Aviso de lista",))

    # a→b mismatch, b→c mismatch and the list-level warning are per transition/list: 3.
    assert check.status == "needs_review"
    assert check.detail == (
        "3 aviso(s) de transición y 2 pista(s) con tempo variable requieren revisión del DJ antes de exportar"
    )


def test_doubtful_key_track_counts_once() -> None:
    tracks = [_track("/m/a.flac"), _track("/m/b.flac", key_estimate=_doubtful()), _track("/m/c.flac")]

    check = _check(tracks)

    assert check.status == "needs_review"
    assert check.detail == "1 pista(s) con tonalidad dudosa requieren revisión del DJ antes de exportar"


def test_all_three_kinds_join_with_commas() -> None:
    tracks = [
        _track("/m/a.flac", tempo_variable=True),
        _track("/m/b.flac", key_estimate=_doubtful(), genre="Rock", tags=("Guitar",)),
        _track("/m/c.flac", tempo_variable=True),
    ]

    check = _check(tracks)

    assert check.detail == (
        "2 aviso(s) de transición, 2 pista(s) con tempo variable y 1 pista(s) con tonalidad dudosa "
        "requieren revisión del DJ antes de exportar"
    )


def test_per_pair_only_keeps_the_previous_message() -> None:
    tracks = [_track("/m/a.flac"), _track("/m/b.flac", genre="Rock", tags=("Guitar",))]

    check = _check(tracks)

    assert check.status == "needs_review"
    assert check.detail == "1 aviso(s) requieren revisión del DJ antes de exportar"


def test_zero_warnings_unchanged() -> None:
    check = _check([_track("/m/a.flac"), _track("/m/b.flac")])

    assert check.status == "ready"
    assert check.detail == "Sin avisos de recomendación ni de transición"
