"""S5 verifier probes: per-track warnings count once; malformed ones fall back to per-pair."""

from pathlib import Path

from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.dj_readiness import build_dj_readiness_report
from xfinaudio.quality.recommendation_quality import build_quality_report
from xfinaudio.recommendation.playlist_service import PlaylistRecommendation
from xfinaudio.recommendation.scoring import score_transition
from xfinaudio.recommendation.strategies import default_strategy_registry

TAIL = "requieren revisión del DJ antes de exportar"


def _t(path: str, **update: object) -> TrackRecord:
    base = TrackRecord(
        path=path,
        title=Path(path).stem,
        artist="Artist",
        bpm=120.0,
        camelot_key="8A",
        energy_level=5,
        genre="House",
        tags=["Peak"],
        metadata_status="complete",
    )
    return base.model_copy(update=update)


def _detail(tracks: list[TrackRecord], extra: dict[int, list[str]] | None = None) -> str:
    scores = [score_transition(a, b) for a, b in zip(tracks, tracks[1:], strict=False)]
    for index, warnings in (extra or {}).items():
        scores[index] = scores[index].model_copy(update={"warnings": [*scores[index].warnings, *warnings]})
    rec = PlaylistRecommendation(
        ordered_tracks=tracks,
        transition_scores=scores,
        strategy=default_strategy_registry().get("build"),
        warnings=[],
        applied_controls={},
        optimizer="probe",
        total_score=sum(s.total_score for s in scores),
    )
    report = build_dj_readiness_report(rec, build_quality_report(rec))
    return next(c.detail for c in report.checks if c.label == "Avisos de transición")


def test_prefix_without_a_side_counts_as_one_transition_warning() -> None:
    tracks = [_t("/m/a.flac"), _t("/m/b.flac"), _t("/m/c.flac")]
    detail = _detail(tracks, {0: ["Tempo variable en la mezcla"], 1: ["Tonalidad dudosa en la "]})
    assert detail == f"2 aviso(s) {TAIL}"


def test_first_and_last_track_each_count_once() -> None:
    tracks = [_t("/m/a.flac", tempo_variable=True), _t("/m/b.flac"), _t("/m/c.flac", tempo_variable=True)]
    assert _detail(tracks) == f"2 pista(s) con tempo variable {TAIL}"


def test_a_track_listed_at_both_ends_counts_once() -> None:
    loop = _t("/m/loop.flac", tempo_variable=True)
    tracks = [loop, _t("/m/b.flac"), _t("/m/c.flac"), loop]
    assert _detail(tracks) == f"1 pista(s) con tempo variable {TAIL}"


def test_a_track_both_tempo_variable_and_doubtful_counts_once_per_kind() -> None:
    from xfinaudio.audio.key_estimate import KeyEstimate, KeyGuess

    doubt = KeyEstimate(edma=KeyGuess(camelot="3B", strength=0.8), bgate=KeyGuess(camelot="3B", strength=0.7))
    tracks = [_t("/m/a.flac"), _t("/m/b.flac", tempo_variable=True, key_estimate=doubt), _t("/m/c.flac")]
    assert _detail(tracks) == f"1 pista(s) con tempo variable y 1 pista(s) con tonalidad dudosa {TAIL}"
