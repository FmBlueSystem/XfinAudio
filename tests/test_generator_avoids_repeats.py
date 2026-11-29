"""Generation never lists two tracks the readiness repeat check would flag (T11).

The readiness check folds a doubled title and tolerates an artist typo
(`quality/duplicate_tracks.py`); the generator, its edits and the replacement
candidates must read repeats the same way, or a fresh list starts out flagged.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fixtures.repeat_library import (
    COME_GO_WITH_ME,
    DISTINCT_SONGS,
    FILLERS,
    GHOSTBUSTERS,
    GHOSTBUSTERS_TYPO,
    OPENING,
    POINT_OF_NO_RETURN,
    TELL_ME_WHY,
    TELL_ME_WHY_ULTIMIX,
    repeat_library,
    track_id,
)
from xfinaudio.headless.backend import HeadlessBackend
from xfinaudio.library.models import TrackRecord
from xfinaudio.quality.duplicate_tracks import find_duplicate_groups, repeated_track_groups, tracks_repeat


def _generate(tmp_path: Path, count: int = DISTINCT_SONGS) -> tuple[HeadlessBackend, dict[str, TrackRecord], dict]:
    backend, records = repeat_library(tmp_path)
    result = backend.execute(
        "prep.generate",
        {"targetTrackCount": count, "startTrackId": track_id(records[OPENING]), "slotRole": "peak_time"},
    )
    return backend, records, result


def _variant_titles(backend: HeadlessBackend) -> dict[str, list[str]]:
    assert backend.plan is not None
    return {
        variant.name: [track.title or "" for track in variant.recommendation.ordered_tracks]
        for variant in backend.plan.variants
    }


def test_a_doubled_title_of_one_artist_enters_the_list_once(tmp_path: Path) -> None:
    backend, _, result = _generate(tmp_path)
    for name, titles in _variant_titles(backend).items():
        assert len([title for title in titles if title in (TELL_ME_WHY, TELL_ME_WHY_ULTIMIX)]) <= 1, (name, titles)
    assert result["duplicateGroups"] == []


def test_an_artist_typo_never_lists_the_same_song_twice(tmp_path: Path) -> None:
    backend, _, result = _generate(tmp_path)
    for name, titles in _variant_titles(backend).items():
        assert not {GHOSTBUSTERS, GHOSTBUSTERS_TYPO} <= set(titles), (name, titles)
    repeat_checks = [check for check in result["readinessChecks"] if check["label"] == "Pistas repetidas"]
    assert [(check["status"], check["detail"]) for check in repeat_checks] == [
        ("ready", "Sin pistas repetidas detectadas")
    ]


def test_every_variant_is_free_of_repeats_and_keeps_every_distinct_song(tmp_path: Path) -> None:
    backend, _, _ = _generate(tmp_path)
    assert backend.plan is not None
    for variant in backend.plan.variants:
        tracks = variant.recommendation.ordered_tracks
        assert find_duplicate_groups(tracks) == [], variant.name
        # The library holds exactly DISTINCT_SONGS songs, so a list of that length needs all of them.
        assert len(tracks) == DISTINCT_SONGS, variant.name


def test_different_songs_of_one_artist_are_both_still_allowed(tmp_path: Path) -> None:
    backend, _, _ = _generate(tmp_path)
    for name, titles in _variant_titles(backend).items():
        assert {POINT_OF_NO_RETURN, COME_GO_WITH_ME} <= set(titles), (name, titles)


@pytest.mark.parametrize("listed_title", [GHOSTBUSTERS, TELL_ME_WHY])
def test_replacement_candidates_never_offer_a_tolerant_repeat_of_a_listed_track(
    tmp_path: Path, listed_title: str
) -> None:
    backend, records, result = _generate(tmp_path)
    by_id = {track_id(record): record for record in records.values()}
    listed = [by_id[track["id"]] for track in result["tracks"]]
    if records[listed_title] not in listed:
        # Swap the song in by hand: the DJ may list either version, candidates must still respect it.
        position = next(index for index, track in enumerate(listed, 1) if track.title in FILLERS)
        result = backend.execute(
            "review.swap",
            {
                "reviewId": result["reviewId"],
                "trackId": result["tracks"][position - 1]["id"],
                "replacementTrackId": track_id(records[listed_title]),
            },
        )
        listed = [by_id[track["id"]] for track in result["tracks"]]
    for position, track in enumerate(listed, 1):
        if track.title == OPENING:
            continue
        offered = backend.execute("review.candidates", {"reviewId": result["reviewId"], "trackId": track_id(track)})
        others = [other for other in listed if other.path != track.path]
        for candidate in offered["candidates"]:
            entering = by_id[candidate["track"]["id"]]
            assert not any(find_duplicate_groups([entering, other]) for other in others), (position, entering.title)


def test_extending_the_list_never_adds_a_tolerant_repeat(tmp_path: Path) -> None:
    backend, _, result = _generate(tmp_path, count=4)
    extended = backend.execute("review.extend", {"reviewId": result["reviewId"], "targetTrackCount": 10})
    titles = [track["title"] for track in extended["tracks"]]
    assert extended["duplicateGroups"] == [], titles
    assert len(titles) == DISTINCT_SONGS, titles


def test_the_shared_grouping_finds_every_pair_the_pairwise_rule_flags() -> None:
    """`repeated_track_groups` buckets the library; it must never miss a pair `tracks_repeat` sees.

    The damaged-title copies sit at cell edges: half time (52.51 against 105.02), a
    duration two seconds away and BPMs either side of the octave wrap (≈64 and ≈128).
    """
    rows = [
        ("9 To 5 [DJ Edit]", "Dolly Parton", 105.02, 153.0),
        ("To 5 (DJ Edit)", "Dolly Parton", 52.51, 155.0),
        ("Blue Monday", "New Order", 127.9, 300.0),
        ("Blue Monday 88", "New Order", 64.1, 301.9),
        ("Tell Me Why", "Exposé", 120.0, 250.0),
        ("Tell Me Why Tell me why (Ultimix)", "Expose", 99.0, 410.0),
        ("Ghostbusters", "Ray Parker Jr.", 116.0, 240.0),
        ("Ghostbusters", "Ray Partker Jr.", 116.0, 330.0),
        ("Point Of No Return", "Exposé", 120.0, 251.0),
    ]
    tracks = [
        TrackRecord(path=f"/{index}.flac", title=title, artist=artist, bpm=bpm, duration=duration)
        for index, (title, artist, bpm, duration) in enumerate(rows)
    ]
    pairs = {
        (left, right)
        for left in range(len(tracks))
        for right in range(left + 1, len(tracks))
        if tracks_repeat(tracks[left], tracks[right])
    }
    assert pairs == {(0, 1), (2, 3), (4, 5), (6, 7)}
    assert repeated_track_groups(tracks) == [[0, 1], [2, 3], [4, 5], [6, 7]]
