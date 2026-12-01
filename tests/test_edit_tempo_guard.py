"""S8: growing or fitting a list keeps the opening-tempo guard generation uses.

`review.extend` and `review.fit_period` add tracks the way generation does. A
result readiness accepts stays exactly as it was; only one readiness would flag
for «Rango de BPM» is redone with the candidates inside the opening's 15 % band
preferred, and that version is kept only when it is no shorter and narrower.
"""

from __future__ import annotations

from tests.test_review_extend import engine_track
from tests.test_review_extend import pinned as pinned_extend
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.bpm_band import MAX_SET_BPM_DRIFT_PERCENT, set_drift
from xfinaudio.recommendation.playlist_service import recommendation_extended, recommendation_fitted


def _paths(tracks: list[TrackRecord]) -> list[str]:
    return [track.path for track in tracks]


def _climbing_list() -> tuple[list[TrackRecord], list[TrackRecord], list[TrackRecord]]:
    """A 120-124 list, a perfectly keyed climb to 139 BPM and clashing tracks near the opening."""
    listed = [
        engine_track("/a.flac", bpm=120.0, key="8A", energy=5),
        engine_track("/b.flac", bpm=122.0, key="8A", energy=6),
        engine_track("/c.flac", bpm=124.0, key="8A", energy=7),
    ]
    climb = [
        engine_track(f"/up{index}.flac", bpm=bpm, key="8A", energy=7)
        for index, bpm in enumerate([127, 130, 133, 136, 139])
    ]
    near = [
        engine_track(f"/in{index}.flac", bpm=bpm, key="3B", energy=5)
        for index, bpm in enumerate([118.0, 121.0, 123.0, 125.0, 119.0])
    ]
    return listed, climb, near


def test_an_extension_that_would_drift_past_the_band_stays_inside_it() -> None:
    listed, climb, near = _climbing_list()
    recommendation = pinned_extend(*listed)

    grown, outside = recommendation_extended(recommendation, [*climb, *near], 8)

    assert len(grown.ordered_tracks) == 8
    assert set_drift(grown.ordered_tracks) <= MAX_SET_BPM_DRIFT_PERCENT, [t.bpm for t in grown.ordered_tracks]
    # The listed tracks all stay, in their order.
    assert [path for path in _paths(grown.ordered_tracks) if path in _paths(listed)] == _paths(listed)
    assert outside == 0
    assert grown.total_score == sum(score.total_score for score in grown.transition_scores)


def test_an_extension_readiness_accepts_is_unchanged() -> None:
    # Six tracks climb to 133 BPM: 10.8 %, which readiness accepts, so the band never runs.
    listed, climb, near = _climbing_list()
    recommendation = pinned_extend(*listed)

    grown, _ = recommendation_extended(recommendation, [*climb, *near], 6)

    assert _paths(grown.ordered_tracks) == ["/a.flac", "/b.flac", "/c.flac", "/up0.flac", "/up1.flac", "/up2.flac"]
    assert set_drift(grown.ordered_tracks) <= MAX_SET_BPM_DRIFT_PERCENT


def test_a_small_pool_still_reaches_the_requested_length() -> None:
    # Only the climb is on offer: the band holds three of its five tracks, so the
    # banded extension would come up short and the full-length one is kept.
    listed, climb, _ = _climbing_list()
    recommendation = pinned_extend(*listed)

    grown, _ = recommendation_extended(recommendation, climb, 8)

    assert len(grown.ordered_tracks) == 8
    assert set(_paths(grown.ordered_tracks)) == set(_paths(listed)) | set(_paths(climb))


def _fit_track(path: str, bpm: float, year: int, *, key: str = "8A") -> TrackRecord:
    return TrackRecord(
        path=path,
        title=path.strip("/").removesuffix(".flac"),
        artist="Artist",
        bpm=bpm,
        camelot_key=key,
        energy_level=5,
        genre="House",
        duration=240,
        metadata_status="complete",
        release_year=year,
        tempo_variable=True,
    )


def _period_list() -> tuple[list[TrackRecord], list[TrackRecord]]:
    """An in-period 120 BPM opening, four 1975 tracks to 136 BPM and the 1987 candidates."""
    listed = [_fit_track("/open.flac", 120.0, 1986)] + [
        _fit_track(f"/old{index}.flac", bpm, 1975) for index, bpm in enumerate([124.0, 128.0, 132.0, 136.0])
    ]
    candidates = [
        _fit_track("/new124.flac", 124.0, 1987),
        _fit_track("/new128.flac", 128.0, 1987),
        _fit_track("/new132.flac", 132.0, 1987),
        # The last slot: a perfectly keyed track past the band, or a clashing one inside it.
        _fit_track("/far.flac", 138.5, 1987),
        _fit_track("/near.flac", 134.0, 1987, key="3B"),
    ]
    return listed, candidates


def test_a_fit_that_would_drift_past_the_band_stays_inside_it() -> None:
    listed, candidates = _period_list()
    recommendation = pinned_extend(*listed)

    fitted = recommendation_fitted(recommendation, candidates, 1985, 1989)

    assert _paths(fitted.ordered_tracks) == [
        "/open.flac",
        "/new124.flac",
        "/new128.flac",
        "/new132.flac",
        "/near.flac",
    ]
    assert set_drift(fitted.ordered_tracks) <= MAX_SET_BPM_DRIFT_PERCENT


def test_a_fit_readiness_accepts_is_unchanged() -> None:
    # Without the far track the fit never leaves the band, so it is exactly the old fit.
    listed, candidates = _period_list()
    recommendation = pinned_extend(*listed)
    candidates = [candidate for candidate in candidates if candidate.path != "/far.flac"]

    fitted = recommendation_fitted(recommendation, candidates, 1985, 1989)

    assert _paths(fitted.ordered_tracks) == [
        "/open.flac",
        "/new124.flac",
        "/new128.flac",
        "/new132.flac",
        "/near.flac",
    ]


def test_a_fit_whose_only_candidate_drifts_still_replaces_every_slot() -> None:
    # The band holds no candidate for the last slot, so the unbanded fit, which
    # replaces one more track, is kept.
    listed, candidates = _period_list()
    recommendation = pinned_extend(*listed)
    candidates = [candidate for candidate in candidates if candidate.path != "/near.flac"]

    fitted = recommendation_fitted(recommendation, candidates, 1985, 1989)

    assert _paths(fitted.ordered_tracks)[-1] == "/far.flac"
    assert all(track.release_year != 1975 for track in fitted.ordered_tracks)


def test_an_empty_list_grows_from_its_first_track_instead_of_crashing() -> None:
    # The only gap of an empty list has no neighbour, so there is no transition to price.
    first = engine_track("/first.flac", bpm=120.0, key="8A", energy=5)
    second = engine_track("/second.flac", bpm=121.0, key="8A", energy=5)
    empty = pinned_extend(first).model_copy(update={"ordered_tracks": [], "transition_scores": [], "total_score": 0.0})

    grown, outside = recommendation_extended(empty, [first, second], 2)

    assert sorted(_paths(grown.ordered_tracks)) == ["/first.flac", "/second.flac"]
    assert len(grown.transition_scores) == 1
    assert outside == 0


def test_a_one_track_list_grows_around_its_track() -> None:
    only = engine_track("/only.flac", bpm=120.0, key="8A", energy=5)
    near = engine_track("/near.flac", bpm=121.0, key="8A", energy=5)

    grown, _ = recommendation_extended(pinned_extend(only), [near], 3)

    assert sorted(_paths(grown.ordered_tracks)) == ["/near.flac", "/only.flac"]
    assert grown.total_score == sum(score.total_score for score in grown.transition_scores)


def test_inside_the_band_an_outside_genre_track_comes_before_an_in_genre_one_past_it() -> None:
    # The documented trade-off (help-5): the band outranks the genre filter in the
    # banded run, because the genre-first order kept only about a third of the
    # narrowing on a real library. The genre filter still decides the normal run.
    listed, climb, near = _climbing_list()
    recommendation = pinned_extend(*listed)
    in_genre = frozenset(_paths(listed) + _paths(climb))

    grown, outside = recommendation_extended(recommendation, [*climb, *near], 8, in_genre_paths=in_genre)

    assert len(grown.ordered_tracks) == 8
    assert set_drift(grown.ordered_tracks) <= MAX_SET_BPM_DRIFT_PERCENT
    assert outside == 2
    assert not {"/up3.flac", "/up4.flac"} & set(_paths(grown.ordered_tracks))
