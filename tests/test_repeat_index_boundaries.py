import math

import pytest

from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.duplicate_tracks import (
    _TEMPO_CELL_WIDTH,
    _TEMPO_CELLS,
    DURATION_TOLERANCE_SECONDS,
    RepeatIndex,
    find_duplicate_groups,
    tracks_repeat,
)


def _t(i, title, artist, dur=None, bpm=None):
    return TrackRecord(
        path=f"/x/{i}.mp3", title=title, artist=artist, duration=dur, bpm=bpm, metadata_status="complete"
    )


def _edges():
    for k in (1, 50, _TEMPO_CELLS - 1):
        e = 2 ** (6 + k * _TEMPO_CELL_WIDTH)
        for f in (1.0, 1.005, 1 / 1.005):
            yield ("9 To 5", "Dolly Parton", 153.0, e), ("To 5", "Dolly Parton", 153.0, e * f), True


CASES = [
    (("Powerless Powerless", "Nelly Furtado"), ("Powerless", "Nelly Furtado"), True),
    (("Song", "Abcde"), ("Song", "Abcdf"), False),
    (("Song", "Abcdef"), ("Song", "Abcdeg"), True),
    (("Song", "Abcdefghijkl"), ("Song", "Abcdefghijxy"), True),
    (("Song", "Abcdefghijkl"), ("Song", "Abcdefghixyz"), False),
    (("9 To 5", "Dolly Parton", 153.0, 105.0), ("To 5", "Dolly Parton", 155.0, 105.0), True),
    (("9 To 5", "Dolly Parton", 153.0, 105.0), ("To 5", "Dolly Parton", 155.0001, 105.0), False),
    (("9 To 5", "Dolly Parton", 199.999, 105.0), ("To 5", "Dolly Parton", 201.999, 105.0), True),
    (("9 To 5", "Dolly Parton", 153.0, 52.51), ("To 5", "Dolly Parton", 153.0, 105.02), True),
    (("9 To 5", "Dolly Parton", 153.0, 30.0), ("To 5", "Dolly Parton", 153.0, 120.0), False),
    (("9 To 5", "Dolly Parton", 153.0, 127.6), ("To 5", "Dolly Parton", 153.0, 128.2), True),
    (("9 To 5", "Dolly Parton", 153.0, 63.9), ("To 5", "Dolly Parton", 153.0, 128.3), True),
    *_edges(),
]


@pytest.mark.parametrize(("left", "right", "expected"), CASES)
def test_repeat_index_matches_the_pairwise_rule_at_every_boundary(left, right, expected):
    a, b = _t(1, *left), _t(2, *right)
    assert tracks_repeat(a, b) is expected
    assert bool(RepeatIndex([a]).matches(b)) is expected
    assert bool(RepeatIndex([b]).matches(a)) is expected
    assert bool(find_duplicate_groups([a, b])) is expected


NON_FINITE = (math.nan, math.inf, -math.inf)


def _all_rules(a, b):
    """Every public route through the shared grouping, which must agree."""
    return {
        tracks_repeat(a, b),
        bool(RepeatIndex([a]).matches(b)),
        bool(RepeatIndex([b]).matches(a)),
        bool(find_duplicate_groups([a, b])),
    }


@pytest.mark.parametrize("duration", NON_FINITE)
@pytest.mark.parametrize("other", [153.0, *NON_FINITE, None])
def test_a_non_finite_duration_counts_as_no_duration_for_rule_b(duration, other):
    # Same artist, damaged title, same BPM: only the durations could pair them.
    a = _t(1, "9 To 5", "Dolly Parton", duration, 105.0)
    b = _t(2, "To 5", "Dolly Parton", other, 105.0)
    assert _all_rules(a, b) == {False}


@pytest.mark.parametrize("duration", NON_FINITE)
def test_a_non_finite_duration_answers_like_a_missing_one(duration):
    a = _t(1, "9 To 5", "Dolly Parton", duration, 105.0)
    b = _t(2, "To 5", "Dolly Parton", 153.0, 105.0)
    a_missing = _t(1, "9 To 5", "Dolly Parton", None, 105.0)
    assert _all_rules(a, b) == _all_rules(a_missing, b)


@pytest.mark.parametrize("duration", NON_FINITE)
@pytest.mark.parametrize("other", [153.0, *NON_FINITE, None])
def test_rule_a_still_matches_a_track_with_a_non_finite_duration(duration, other):
    a = _t(1, "Tell Me Why", "Exposé", duration, 105.0)
    b = _t(2, "Tell Me Why", "Expose", other, 105.0)
    assert _all_rules(a, b) == {True}


@pytest.mark.parametrize("duration", NON_FINITE)
def test_a_non_finite_duration_never_breaks_a_whole_index(duration):
    tracks = [
        _t(1, "9 To 5", "Dolly Parton", 153.0, 105.0),
        _t(2, "To 5", "Dolly Parton", duration, 105.0),
        _t(3, "Jolene", "Dolly Parton", duration, 110.0),
        _t(4, "Jolene", "Dolly Parton", 160.0, 110.0),
    ]
    index = RepeatIndex(tracks)
    assert index.matches(tracks[1]) == [1]
    assert index.matches(tracks[2]) == [2, 3]
    assert [group.positions for group in find_duplicate_groups(tracks)] == [(3, 4)]


def _recording(i, title, duration):
    return _t(i, title, "Dolly Parton", duration, 105.0)


def test_rounding_at_a_duration_cell_edge_never_hides_a_pair():
    # abs(4.0 - nextafter(2.0, 0.0)) rounds to exactly 2.0, so rule B matches,
    # yet the two durations sit two duration cells apart.
    a = _recording(1, "9 To 5", math.nextafter(2.0, 0.0))
    b = _recording(2, "To 5", 4.0)
    assert _all_rules(a, b) == {True}


def _near_cell_edges():
    """Durations one ulp around, and on, every duration-cell edge in a song's range."""
    width = DURATION_TOLERANCE_SECONDS
    for step in range(0, 400):
        edge = step * width
        below, above = math.nextafter(edge, -math.inf), math.nextafter(edge, math.inf)
        yield from (below, edge, above)


def test_repeat_index_matches_the_pairwise_rule_near_every_duration_cell_edge():
    durations = sorted(set(_near_cell_edges()))
    misses = []
    for left in durations:
        a = _recording(1, "9 To 5", left)
        for offset in (
            DURATION_TOLERANCE_SECONDS,
            math.nextafter(DURATION_TOLERANCE_SECONDS, 0.0),
            math.nextafter(DURATION_TOLERANCE_SECONDS, math.inf),
            2 * DURATION_TOLERANCE_SECONDS,
        ):
            for right in (left + offset, left - offset, math.nextafter(left + offset, math.inf)):
                b = _recording(2, "To 5", right)
                expected = tracks_repeat(a, b)
                if {
                    expected,
                    bool(RepeatIndex([a]).matches(b)),
                    bool(RepeatIndex([b]).matches(a)),
                } != {expected}:
                    misses.append((left, right))
    assert misses == []
