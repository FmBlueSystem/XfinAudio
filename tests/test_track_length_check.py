"""«Duración de las pistas»: short DJ edits inside a set of long mixes (T8/S12).

A review warning only: it never blocks, never changes the generated list and
names each short track once, the way «Avisos de transición» counts per track (T4).
"""

from __future__ import annotations

from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.dj_readiness import DjReadinessCheck, build_dj_readiness_report
from xfinaudio.quality.recommendation_quality import build_quality_report
from xfinaudio.recommendation.playlist_service import PlaylistRecommendation
from xfinaudio.recommendation.scoring import score_transition
from xfinaudio.recommendation.strategies import default_strategy_registry

LABEL = "Duración de las pistas"


def _track(path: str, title: str, duration: float | None) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=title,
        artist="Artist",
        bpm=120.0,
        camelot_key="8A",
        energy_level=5,
        genre="House",
        duration=duration,
        metadata_status="complete",
    )


def _check(tracks: list[TrackRecord]) -> DjReadinessCheck | None:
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
    return next((check for check in report.checks if check.label == LABEL), None)


def test_short_edits_in_a_long_set_are_named_once_and_need_review() -> None:
    giant = _track("/m/giant.flac", "Giant [DJ Edit]", 108.0)
    tracks = [
        _track("/m/a.flac", "Long A", 400.0),
        giant,
        _track("/m/b.flac", "Long B", 420.0),
        _track("/m/c.flac", "Short C", 130.0),
        _track("/m/d.flac", "Long D", 500.0),
        _track("/m/e.flac", "Short E", 168.9),
        _track("/m/f.flac", "Long F", 360.0),
        # The same short file twice is one short track, not two (T4 per-track counting).
        giant,
    ]

    check = _check(tracks)

    assert check is not None
    assert check.status == "needs_review"
    assert check.detail == (
        "Hay 3 versiones cortas (menos de 3:00) en un set de pistas largas: "
        "Giant [DJ Edit] 1:48, Short C 2:10 y Short E 2:48 — "
        "exportación permitida; cámbialas por la versión extendida si quieres duraciones parecidas"
    )


def test_one_short_edit_uses_the_singular() -> None:
    tracks = [_track(f"/m/{n}.flac", f"Long {n}", 400.0) for n in range(3)]
    tracks.insert(1, _track("/m/edit.flac", "Edit", 179.0))

    check = _check(tracks)

    assert check is not None
    assert check.status == "needs_review"
    assert check.detail.startswith("Hay 1 versión corta (menos de 3:00) en un set de pistas largas: Edit 2:59 — ")


def test_a_set_of_long_tracks_is_ready() -> None:
    tracks = [_track(f"/m/{n}.flac", f"Long {n}", 300.0 + n * 60) for n in range(4)]

    check = _check(tracks)

    assert check is not None
    assert check.status == "ready"
    assert check.detail == "Duraciones parecidas: no hay versiones cortas en un set de pistas largas"


def test_a_set_of_short_edits_is_ready_because_the_lengths_match() -> None:
    tracks = [_track(f"/m/{n}.flac", f"Edit {n}", 110.0 + n * 20) for n in range(4)]

    check = _check(tracks)

    assert check is not None
    assert check.status == "ready"


def test_a_median_at_five_minutes_or_unknown_durations_never_warn() -> None:
    # The median must be over 5:00; exactly 5:00 is not a long set.
    at_line = [_track("/m/s.flac", "Short", 120.0), *(_track(f"/m/{n}.flac", f"T{n}", 300.0) for n in range(2))]
    unknown = [_track("/m/s.flac", "Short", 120.0), *(_track(f"/m/{n}.flac", f"T{n}", None) for n in range(3))]

    for tracks in (at_line, unknown):
        check = _check(tracks)
        assert check is not None
        assert check.status == "ready"


LONG_LABEL = "Pistas muy largas"


def _long_check(tracks: list[TrackRecord]) -> DjReadinessCheck | None:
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
    return next((check for check in report.checks if check.label == LONG_LABEL), None)


def test_an_eighteen_minute_medley_is_named_and_the_short_edit_check_is_unchanged() -> None:
    tracks = [
        _track("/m/a.flac", "Long A", 400.0),
        _track("/m/medley.flac", "Megamix Medley", 1089.0),
        _track("/m/b.flac", "Long B", 420.0),
        _track("/m/edit.flac", "Edit", 160.0),
        _track("/m/c.flac", "Long C", 380.0),
    ]

    long_check = _long_check(tracks)
    short_check = _check(tracks)

    assert long_check is not None
    assert long_check.status == "needs_review"
    assert long_check.detail == (
        "Hay 1 pista muy larga (más de 12:00) en un set de pistas más cortas: Megamix Medley 18:09 — "
        "exportación permitida; cámbiala por una versión más corta si quieres duraciones parecidas"
    )
    assert short_check is not None
    assert short_check.detail == (
        "Hay 1 versión corta (menos de 3:00) en un set de pistas largas: Edit 2:40 — "
        "exportación permitida; cámbiala por la versión extendida si quieres duraciones parecidas"
    )


def test_two_long_tracks_use_the_plural_and_twelve_minutes_exactly_is_not_long() -> None:
    tracks = [
        _track("/m/a.flac", "A", 300.0),
        _track("/m/x.flac", "X", 800.0),
        _track("/m/b.flac", "B", 320.0),
        _track("/m/at.flac", "At Line", 720.0),
        _track("/m/y.flac", "Y", 900.0),
        _track("/m/c.flac", "C", 340.0),
        _track("/m/d.flac", "D", 360.0),
    ]

    check = _long_check(tracks)

    assert check is not None
    assert check.status == "needs_review"
    assert check.detail.startswith(
        "Hay 2 pistas muy largas (más de 12:00) en un set de pistas más cortas: X 13:20 y Y 15:00 — "
    )
    assert check.detail.endswith("cámbialas por una versión más corta si quieres duraciones parecidas")


def test_a_set_of_long_mixes_or_of_normal_tracks_is_ready() -> None:
    all_long = [_track(f"/m/{n}.flac", f"Mix {n}", 800.0 + n * 60) for n in range(4)]
    normal = [_track(f"/m/{n}.flac", f"T{n}", 300.0 + n * 30) for n in range(4)]

    for tracks in (all_long, normal):
        check = _long_check(tracks)
        assert check is not None
        assert check.status == "ready"
        assert check.detail == "Duraciones parecidas: no hay pistas muy largas en un set de pistas más cortas"
