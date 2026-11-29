"""Tolerant repeat detection (S2): artist typos and mix-suffixed or repeated titles.

Every case goes through the public `find_duplicate_groups`, the function the
DJ readiness report calls. Durations deliberately differ by far more than the
damaged-title rule's tolerance, so a group here can only come from the
same-song rule.
"""

from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.duplicate_tracks import SAME_SONG, find_duplicate_groups


def _track(path: str, title: str, artist: str, *, duration: float, bpm: float = 118.0) -> TrackRecord:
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


def test_artist_typo_and_mix_suffix_still_group_ghostbusters() -> None:
    tracks = [
        _track("/m/ghost-kwik.mp3", "Ghostbusters (kwikMIX by Paul Goodyear)", "Ray Partker Jr.", duration=170.0),
        _track("/m/ghost.mp3", "Ghostbusters", "Ray Parker Jr.", duration=240.0, bpm=114.0),
    ]

    groups = find_duplicate_groups(tracks)

    assert [group.positions for group in groups] == [(1, 2)]
    assert groups[0].reason == SAME_SONG


def test_repeated_title_with_mix_suffix_groups_powerless() -> None:
    tracks = [
        _track(
            "/m/powerless-mix.mp3",
            "Powerless (Say What You Want) (Mix by Jim Thias) Powerless (Say What You Want)",
            "Nelly Furtado",
            duration=300.0,
        ),
        _track("/m/powerless.mp3", "Powerless (Say What You Want)", "Nelly Furtado", duration=231.0),
    ]

    groups = find_duplicate_groups(tracks)

    assert [group.positions for group in groups] == [(1, 2)]
    assert groups[0].reason == SAME_SONG


def test_version_suffixes_in_brackets_and_parentheses_group() -> None:
    titles = ["Vogue [DJ Edit]", "Vogue (Extended Version)", "Vogue (Clean)", "Vogue (2019 Remaster)"]
    tracks = [
        _track(f"/m/vogue-{index}.mp3", title, "Madonna", duration=150.0 + 60.0 * index)
        for index, title in enumerate(titles)
    ]

    groups = find_duplicate_groups(tracks)

    assert [group.positions for group in groups] == [(1, 2, 3, 4)]


def test_different_songs_by_the_same_artist_are_not_grouped() -> None:
    tracks = [
        _track("/m/prayer.mp3", "Like a Prayer (Extended Mix)", "Madonna", duration=200.0),
        _track("/m/virgin.mp3", "Like a Virgin (Extended Mix)", "Madonna", duration=200.0),
    ]

    assert find_duplicate_groups(tracks) == []


def test_same_title_by_clearly_different_artists_is_not_grouped() -> None:
    tracks = [
        _track("/m/hello-adele.mp3", "Hello", "Adele", duration=295.0),
        _track("/m/hello-lionel.mp3", "Hello", "Lionel Richie", duration=250.0),
        _track("/m/hold-on-wp.mp3", "Hold On", "Wilson Phillips", duration=266.0),
        _track("/m/hold-on-en-vogue.mp3", "Hold On", "En Vogue", duration=301.0),
    ]

    assert find_duplicate_groups(tracks) == []


def test_short_artist_names_need_an_exact_match() -> None:
    # One edit apart but only four letters long: a typo cannot be told apart
    # from a different act, so short names never use the edit-distance allowance.
    tracks = [
        _track("/m/africa-toto.mp3", "Africa", "Toto", duration=295.0),
        _track("/m/africa-tito.mp3", "Africa", "Tito", duration=250.0),
    ]

    assert find_duplicate_groups(tracks) == []


def test_accents_case_feat_and_ampersand_are_ignored_for_artists() -> None:
    tracks = [
        _track("/m/eres-radio.mp3", "Eres (Radio Edit)", "CAFÉ TACVBA", duration=200.0),
        _track("/m/eres.mp3", "Eres", "Cafe Tacuba", duration=260.0),
        _track("/m/sept-1.mp3", "September", "Earth, Wind & Fire", duration=215.0),
        _track("/m/sept-2.mp3", "September (Extended)", "Earth Wind and Fire feat. Guest", duration=330.0),
    ]

    groups = find_duplicate_groups(tracks)

    assert [group.positions for group in groups] == [(1, 2), (3, 4)]
    assert all(group.reason == SAME_SONG for group in groups)
