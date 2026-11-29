"""Independent verifier probes for T10 (arc_scale, drift, long tracks)."""

from __future__ import annotations

import pytest

from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.dj_readiness import build_dj_readiness_report
from xfinaudio.quality.recommendation_quality import build_quality_report
from xfinaudio.recommendation.energy_arc import arc_scale
from xfinaudio.recommendation.playlist_service import PlaylistRecommendation
from xfinaudio.recommendation.scoring import score_transition
from xfinaudio.recommendation.strategies import default_strategy_registry


@pytest.mark.parametrize("strategy", ["harmonic_journey", "warmup", "build", "peak_time"])
def test_high_shapes_anchor_a_narrow_domain_at_the_top(strategy):  # Part 1
    assert arc_scale(7, 8, strategy) == (5, 3)


@pytest.mark.parametrize("strategy", ["chill", "same_energy", "same_color_energy", "unknown"])
def test_other_shapes_centre_a_narrow_domain(strategy):  # Part 1
    # Centring keeps the domain midpoint: 7..8 (midpoint 7.5) widened to a span of 3 runs 6..9,
    # so the floor is 7.5 - 1.5 = 6.0 (the original probe's 6.5 was a transcription error).
    assert arc_scale(7, 8, strategy) == (6.0, 3)


@pytest.mark.parametrize("strategy", ["peak_time", "chill", "warmup"])
def test_a_three_step_domain_is_untouched(strategy):  # Part 1
    assert arc_scale(5, 8, strategy) == (5, 3) and arc_scale(3, 8, strategy) == (3, 5)


def _t(i, bpm=124.0, key="8A", dur=360.0):
    return TrackRecord(
        path=f"/p/{i}.flac",
        title=f"T{i}",
        artist="A",
        bpm=bpm,
        camelot_key=key,
        energy_level=5,
        genre="House",
        duration=dur,
        metadata_status="complete",
    )


def _check(tracks, label):
    tr = [score_transition(a, b) for a, b in zip(tracks, tracks[1:], strict=False)]
    rec = PlaylistRecommendation(
        ordered_tracks=tracks,
        transition_scores=tr,
        strategy=default_strategy_registry().get("build"),
        warnings=[],
        applied_controls={},
        optimizer="probe",
        total_score=sum(x.total_score for x in tr),
    )
    report = build_dj_readiness_report(rec, build_quality_report(rec))
    return next(c for c in report.checks if c.label == label).status


@pytest.mark.parametrize(("high", "status"), [(115.0, "ready"), (115.0001, "needs_review")])
def test_drift_boundary_is_strictly_over_15_percent(high, status):  # Part 2 drift
    tracks = [_t(i, bpm=100 + (high - 100) * i / 5) for i in range(6)]
    assert _check(tracks, "Rango de BPM") == status


def test_drift_folds_a_half_tempo_track_onto_the_median():  # Part 2 folding
    tracks = [_t(i, bpm=b) for i, b in enumerate([120, 122, 125, 128, 130, 62])]
    assert _check(tracks, "Rango de BPM") == "ready"


@pytest.mark.parametrize(
    ("durs", "status"),
    [([300] * 5 + [720], "ready"), ([300] * 5 + [721], "needs_review"), ([730, 740, 750, 760, 800], "ready")],
)
def test_long_track_boundaries(durs, status):  # Part 2 long tracks
    assert _check([_t(i, dur=d) for i, d in enumerate(durs)], "Pistas muy largas") == status


def test_malformed_keys_never_block_the_clash_check():  # Part 2 never blocks
    tracks = [_t(i, key=k) for i, k in enumerate(["8A", "", "zz", "13A", "2B"])]
    assert _check(tracks, "Compatibilidad armónica") in {"ready", "needs_review"}
