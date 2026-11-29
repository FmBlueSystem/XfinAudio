"""T10 verifier fixes: advisory checks never gate Live, every variant counts its checks,
drift folds to the nearest octave, threshold texts never contradict, warnings count once."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from xfinaudio.application.live_assistance import live_session_ready, rank_live_candidates
from xfinaudio.headless.backend import HeadlessBackend
from xfinaudio.headless.common import BackendError
from xfinaudio.headless.review_store import read_review, store_path
from xfinaudio.library.models import TrackRecord
from xfinaudio.quality import dj_readiness
from xfinaudio.quality.dj_readiness import (
    ADVISORY_CHECK_LABELS,
    DjReadinessCheck,
    build_dj_readiness_report,
    headline_review_count,
)
from xfinaudio.quality.recommendation_quality import build_quality_report
from xfinaudio.recommendation.playlist_service import PlaylistRecommendation
from xfinaudio.recommendation.scoring import score_transition
from xfinaudio.recommendation.strategies import default_strategy_registry

FIXTURES = Path(__file__).resolve().parents[1] / "desktop-electron/tests/fixtures/music"


def _track(i: int, *, bpm: float = 124.0, key: str = "8A", energy: int = 5, duration: float = 360.0) -> TrackRecord:
    return TrackRecord(
        path=f"/m/{i}.flac",
        title=f"T{i}",
        artist="A",
        bpm=bpm,
        camelot_key=key,
        energy_level=energy,
        genre="House",
        duration=duration,
        metadata_status="complete",
    )


def _recommendation(tracks: list[TrackRecord], warnings: list[str] | None = None) -> PlaylistRecommendation:
    scores = [score_transition(left, right) for left, right in zip(tracks, tracks[1:], strict=False)]
    return PlaylistRecommendation(
        ordered_tracks=tracks,
        transition_scores=scores,
        strategy=default_strategy_registry().get("same_energy"),
        warnings=warnings or [],
        applied_controls={},
        optimizer="test",
        total_score=sum(score.total_score for score in scores),
    )


def _report(recommendation: PlaylistRecommendation):
    return build_dj_readiness_report(recommendation, build_quality_report(recommendation))


def _check(tracks: list[TrackRecord], label: str) -> DjReadinessCheck:
    return next(check for check in _report(_recommendation(tracks)).checks if check.label == label)


def test_the_four_advisory_labels_are_defined_once() -> None:
    expected = {"Compatibilidad armónica", "Rango de BPM", "Pistas muy largas", "Duración de las pistas"}
    assert set(ADVISORY_CHECK_LABELS) == expected


def test_a_set_flagged_only_by_advisory_checks_is_live_ready_with_candidates() -> None:
    # One 13-minute track: «Pistas muy largas» needs review, nothing else does.
    tracks = [_track(i, duration=780.0 if i == 2 else 360.0) for i in range(4)]
    recommendation = _recommendation(tracks)
    report = _report(recommendation)
    pending = {check.label for check in report.checks if check.status != "ready"}
    assert pending == {"Pistas muy largas"}

    assert live_session_ready(recommendation, report) is True
    assert rank_live_candidates(recommendation, (tracks[0].path,))


def test_a_drifting_set_with_a_key_clash_is_still_live_ready() -> None:
    # Steps of 2.5 % stay under the adjacent BPM limit; the walk drifts 16 %; one key clash.
    bpms = [120.0 * 1.025**i for i in range(7)]
    keys = ["8A"] * 6 + ["2B"]
    tracks = [_track(i, bpm=bpm, key=key) for i, (bpm, key) in enumerate(zip(bpms, keys, strict=True))]
    recommendation = _recommendation(tracks)
    report = _report(recommendation)
    pending = {check.label for check in report.checks if check.status != "ready"}
    assert pending == {"Rango de BPM", "Compatibilidad armónica"}

    assert live_session_ready(recommendation, report) is True
    assert rank_live_candidates(recommendation, (tracks[0].path,))


def test_a_non_advisory_review_check_still_refuses_live() -> None:
    tracks = [_track(0, energy=3), _track(1, energy=6), _track(2, energy=6), _track(3, energy=6)]
    recommendation = _recommendation(tracks)
    report = _report(recommendation)
    energy = next(check for check in report.checks if check.label == "Continuidad de energía")
    assert energy.status == "needs_review"

    assert live_session_ready(recommendation, report) is False
    assert rank_live_candidates(recommendation, (tracks[0].path,)) == []


@pytest.fixture
def backend(tmp_path):
    root = tmp_path / "music"
    shutil.copytree(FIXTURES, root)
    backend = HeadlessBackend(tmp_path / "data")
    backend.execute("library.scan", {"root": str(root)})
    return backend


def _flag(monkeypatch, name: str, label: str) -> None:
    monkeypatch.setattr(
        dj_readiness,
        name,
        lambda recommendation: DjReadinessCheck(label=label, status="needs_review", detail="Revisa"),
    )


def test_headless_live_opens_with_candidates_when_only_an_advisory_check_needs_review(backend, monkeypatch) -> None:
    _flag(monkeypatch, "_long_track_check", "Pistas muy largas")
    review = backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Advisory"})
    assert review["readiness"] == "needs_review"

    live = backend.execute("live.open", {"reviewId": review["reviewId"]})

    assert live["candidates"]


def test_headless_live_still_refuses_a_non_advisory_review_check(backend, monkeypatch) -> None:
    _flag(monkeypatch, "_energy_continuity_check", "Continuidad de energía")
    review = backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Energy"})

    with pytest.raises(BackendError, match="Resolve all readiness warnings"):
        backend.execute("live.open", {"reviewId": review["reviewId"]})


def test_every_variant_summary_publishes_its_own_review_count(backend, monkeypatch) -> None:
    _flag(monkeypatch, "_long_track_check", "Pistas muy largas")
    review = backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Counts"})
    plan = {item.name: item for item in backend.plan.variants}

    for summary in review["variants"]:
        item = plan[summary["name"]]
        assert summary["readinessReviewCount"] == headline_review_count(item.recommendation, item.readiness)
        assert summary["readinessReviewCount"] >= 1


def test_drift_folds_each_tempo_to_the_nearest_octave_of_the_median() -> None:
    tracks = [_track(i, bpm=b) for i, b in enumerate([120, 122, 125, 128, 130, 62])]
    assert _check(tracks, "Rango de BPM").status == "ready"
    quarter = [_track(i, bpm=b) for i, b in enumerate([120, 122, 125, 128, 130, 31.5])]
    assert _check(quarter, "Rango de BPM").status == "ready"


def test_real_drift_is_still_flagged_next_to_a_half_tempo_track() -> None:
    tracks = [_track(i, bpm=b) for i, b in enumerate([110, 118, 126, 134, 140, 62])]
    check = _check(tracks, "Rango de BPM")
    assert check.status == "needs_review"
    assert "(de 110,0 a 140,0)" in check.detail


def test_drift_text_never_rounds_onto_the_threshold() -> None:
    tracks = [_track(i, bpm=100 + 15.0001 * i / 5) for i in range(6)]
    check = _check(tracks, "Rango de BPM")
    assert check.status == "needs_review"
    assert "un 15 %" not in check.detail
    assert "un 15,0001 % a lo largo del set" in check.detail
    assert "por encima del 15 %" in check.detail
    # The range shows enough decimals to agree with the percentage: never «de 100,0 a 115,0».
    assert "(de 100,0000 a 115,0001)" in check.detail
    assert "." not in check.detail.split("(de ")[1].split(")")[0]


def test_drift_past_the_precision_limit_reads_as_an_inequality() -> None:
    tracks = [_track(i, bpm=b) for i, b in enumerate([100.0, 115.0000001])]
    check = _check(tracks, "Rango de BPM")
    assert check.status == "needs_review"
    assert check.detail.startswith("El BPM se aleja más del 15 % a lo largo del set (de 100,0 a más de 115,0)")
    assert "15,000000" not in check.detail
    assert "115,000000" not in check.detail


def test_drift_of_exactly_fifteen_percent_stays_ready() -> None:
    tracks = [_track(i, bpm=b) for i, b in enumerate([100.0, 115.0])]
    check = _check(tracks, "Rango de BPM")
    assert check.status == "ready"
    assert check.detail == "El BPM varía un 15 % a lo largo del set (de 100,0 a 115,0), dentro del 15 %"


def test_long_track_past_the_precision_limit_reads_as_an_inequality() -> None:
    tracks = [_track(i, duration=720.0000001 if i == 5 else 300.0) for i in range(6)]
    check = _check(tracks, "Pistas muy largas")
    assert check.status == "needs_review"
    assert "T5 más de 12:00 " in check.detail
    assert "T5 12:00" not in check.detail


def test_drift_range_never_reads_on_the_wrong_side_of_the_threshold() -> None:
    tracks = [_track(i, bpm=b) for i, b in enumerate([100.04, 104, 108, 112, 115.04, 115.04])]
    check = _check(tracks, "Rango de BPM")
    assert check.status == "ready"
    assert "(de 100,0 a 115,0)" in check.detail


def test_drift_text_keeps_whole_percents_when_they_do_not_contradict() -> None:
    tracks = [_track(i, bpm=b) for i, b in enumerate([115.7, 120, 125, 130, 140, 149.8])]
    detail = _check(tracks, "Rango de BPM").detail
    assert "un 29 % a lo largo del set (de 115,7 a 149,8)" in detail


def test_long_track_text_never_truncates_onto_the_threshold() -> None:
    tracks = [_track(i, duration=720.4 if i == 5 else 300.0) for i in range(6)]
    check = _check(tracks, "Pistas muy largas")
    assert check.status == "needs_review"
    assert "T5 12:00,4" in check.detail
    assert "T5 12:00 " not in check.detail


def test_a_list_warning_is_counted_once_in_the_headline() -> None:
    tracks = [_track(i) for i in range(4)]
    recommendation = _recommendation(tracks, warnings=["Cambios espectrales: MIXED→GREEN"])
    report = _report(recommendation)
    transition = next(check for check in report.checks if check.label == "Avisos de transición")
    assert transition.status == "needs_review"

    # The headline counts «Cambios espectrales» itself; «Avisos de transición» covers nothing more.
    assert headline_review_count(recommendation, report) == report.review_count - 1


def test_transition_warnings_still_count_their_check_in_the_headline() -> None:
    tracks = [_track(0), _track(1, key=""), _track(2), _track(3)]
    recommendation = _recommendation(tracks, warnings=["Cambios espectrales: MIXED→GREEN"])
    assert any(score.warnings for score in recommendation.transition_scores)
    report = _report(recommendation)
    assert next(c for c in report.checks if c.label == "Avisos de transición").status == "needs_review"
    assert headline_review_count(recommendation, report) == report.review_count


def _stored(backend) -> tuple[Path, dict]:
    path = store_path(backend.data_dir)
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_the_stored_review_round_trips_the_variant_review_count(backend) -> None:
    review = backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Stored"})
    _, payload = _stored(backend)

    assert [item["readinessReviewCount"] for item in payload["variants"]] == [
        item["readinessReviewCount"] for item in review["variants"]
    ]
    assert read_review(backend.data_dir) == payload


def test_an_older_stored_review_without_the_count_still_loads(backend) -> None:
    backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Older"})
    path, payload = _stored(backend)
    for item in payload["variants"]:
        del item["readinessReviewCount"]
    path.write_text(json.dumps(payload), encoding="utf-8")

    assert read_review(backend.data_dir) == payload


@pytest.mark.parametrize("value", [-1, 1.5, True, "2", None])
def test_a_malformed_variant_review_count_is_rejected(backend, value) -> None:
    backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Malformed"})
    path, payload = _stored(backend)
    payload["variants"][0]["readinessReviewCount"] = value
    path.write_text(json.dumps(payload), encoding="utf-8")

    assert read_review(backend.data_dir) is None


def _inject_source_check(monkeypatch, label: str) -> None:
    from xfinaudio.headless import serato_source

    original = serato_source.build_dj_readiness_report

    def patched(*args, **kwargs):
        report = original(*args, **kwargs)
        extra = DjReadinessCheck(label=label, status="needs_review", detail="Inyectado")
        return report.model_copy(
            update={
                "checks": [*report.checks, extra],
                "status": "blocked" if report.status == "blocked" else "needs_review",
                "review_count": report.review_count + 1,
            }
        )

    monkeypatch.setattr(serato_source, "build_dj_readiness_report", patched)


def test_headless_live_refuses_a_non_advisory_check_in_the_source_report(backend, monkeypatch) -> None:
    _flag(monkeypatch, "_long_track_check", "Pistas muy largas")
    review = backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Source"})
    _inject_source_check(monkeypatch, "Continuidad de energía")

    with pytest.raises(BackendError, match="Resolve all readiness warnings before starting Live guidance"):
        backend.execute("live.open", {"reviewId": review["reviewId"]})


def test_headless_live_opens_when_the_source_report_adds_only_an_advisory_check(backend, monkeypatch) -> None:
    review = backend.execute("prep.generate", {"targetTrackCount": 4, "name": "Advisory source"})
    _inject_source_check(monkeypatch, "Compatibilidad armónica")

    live = backend.execute("live.open", {"reviewId": review["reviewId"]})

    assert live["candidates"]
