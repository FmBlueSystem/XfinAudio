"""S2 verifier probes: tolerant artist/mix matching without merging different songs."""

import pytest

from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.duplicate_tracks import SAME_SONG, find_duplicate_groups


def _t(path: str, title: str, artist: str, duration: float, bpm: float = 118.0) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=title,
        artist=artist,
        bpm=bpm,
        camelot_key="8A",
        energy_level=7,
        energy_in=7,
        energy_out=7,
        duration=duration,
        genre="Pop & Dance",
        metadata_status="complete",
    )


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (("Like a Prayer (Extended Mix)", "Madonna"), ("Like a Virgin (Extended Mix)", "Madonna")),
        (("Vogue [DJ Edit]", "Madonna"), ("Frozen (Extended)", "Madonna")),
        (("Holiday", "Madonna"), ("Hung Up (Radio Edit)", "Madonna")),
        (("Hello", "Adele"), ("Hello", "Lionel Richie")),
        (("Ghostbusters", "Ray Partker Jr."), ("A Woman Needs Love", "Ray Parker Jr.")),
        (("Grease", "Franki Valli"), ("Sherry", "Frankie Valli")),
        (("Mickey", "Toni Basil"), ("Over My Head", "Tony Basil")),
        (("Disco Inferno", "The Tramps"), ("That's Where the Happy People Go", "The Trammps")),
        (("Finally", "Ce Ce Peniston"), ("We Got a Love Thang", "CeCe Peniston")),
        (("Africa", "Toto"), ("Africa", "Tito")),
    ],
)
def test_different_songs_never_merge(left: tuple[str, str], right: tuple[str, str]) -> None:
    tracks = [_t("/m/a.mp3", *left, duration=200.0), _t("/m/b.mp3", *right, duration=320.0, bpm=100.0)]
    assert find_duplicate_groups(tracks) == []


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (("Ghostbusters", "Ray Partker Jr."), ("Ghostbusters", "Ray Parker Jr.")),
        (("Ghostbusters (kwikMIX by Paul Goodyear)", "Ray Partker Jr."), ("Ghostbusters", "Ray Parker Jr.")),
        (("Ghostbusters", "Ray Parker Jr."), ("Ghostbusters (kwikMIX by Paul Goodyear)", "Ray Partker Jr.")),
        (
            ('Ghostbusters ("Searchin\' For The Spirit" Remix)', "Ray Parker Jr."),
            ("Ghostbusters (kwikMIX by Paul Goodyear)", "Ray Partker Jr."),
        ),
    ],
)
def test_ghostbusters_spellings_merge(left: tuple[str, str], right: tuple[str, str]) -> None:
    tracks = [_t("/m/a.mp3", *left, duration=182.0, bpm=120.0), _t("/m/b.mp3", *right, duration=328.0, bpm=114.0)]
    groups = find_duplicate_groups(tracks)
    assert [g.positions for g in groups] == [(1, 2)]
    assert groups[0].reason == SAME_SONG


def test_ghostbusters_merge_does_not_pull_in_other_songs() -> None:
    tracks = [
        _t("/m/1.mp3", "Ghostbusters", "Ray Parker Jr.", 240.0),
        _t("/m/2.mp3", "Hello", "Adele", 295.0),
        _t("/m/3.mp3", "Ghostbusters (kwikMIX by Paul Goodyear)", "Ray Partker Jr.", 182.0, 120.0),
        _t("/m/4.mp3", "Hello", "Lionel Richie", 250.0),
        _t("/m/5.mp3", "A Woman Needs Love", "Ray Parker Jr.", 260.0),
    ]
    assert [g.positions for g in find_duplicate_groups(tracks)] == [(1, 3)]
