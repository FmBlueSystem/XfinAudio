"""Ranked replacement candidates and the «Resolver repetidos» edit of a review (T5, S3)."""

from __future__ import annotations

from pathlib import Path

import pytest

from xfinaudio.headless.backend import HeadlessBackend
from xfinaudio.headless.common import BackendError, _public_track
from xfinaudio.library.models import TrackRecord

PREVIEW_MESSAGE = "Solo es una vista previa; todavía no se ha aplicado nada."


def _record(root: Path, index: int, title: str, artist: str, *, bpm: float = 120, key: str = "8A", energy: int = 5):
    return TrackRecord(
        path=str(root / f"{index:03}.flac"),
        title=title,
        artist=artist,
        bpm=bpm,
        camelot_key=key,
        energy_level=energy,
        duration=200 + index,
        genre="House",
        metadata_status="complete",
    )


def library(tmp_path: Path) -> tuple[HeadlessBackend, dict[str, TrackRecord]]:
    """Ten list tracks, two repeated pairs (artist typo, doubled title) and six spares."""
    root = tmp_path / "music"
    root.mkdir()
    records = [_record(root, index, f"Track {index}", "Artist") for index in range(10)]
    records += [
        _record(root, 10, "Ghostbusters", "Ray Parker Jr."),
        _record(root, 11, "Ghostbusters (kwikMIX by DJ X)", "Ray Partker Jr."),
        _record(root, 12, "Powerless", "Nelly Furtado"),
        _record(root, 13, "Powerless Powerless", "Nelly Furtado"),
    ]
    records += [
        _record(root, 14 + offset, f"Spare {offset}", "Other", bpm=120 + offset, key=("8A", "9A", "7A")[offset % 3])
        for offset in range(6)
    ]
    for record in records:
        Path(record.path).touch()
    backend = HeadlessBackend(tmp_path / "data")
    backend.roots = [root]
    backend.repository.save_scan_results(records)
    return backend, {record.title or "": record for record in records}


def tid(record: TrackRecord) -> str:
    return _public_track(record)["id"]


def ids(result: dict) -> list[str]:
    return [track["id"] for track in result["tracks"]]


def swapped(backend: HeadlessBackend, result: dict, position: int, record: TrackRecord) -> dict:
    return backend.execute(
        "review.swap",
        {
            "reviewId": result["reviewId"],
            "trackId": result["tracks"][position - 1]["id"],
            "replacementTrackId": tid(record),
        },
    )


def with_repeats(tmp_path: Path, *, pairs: int = 2) -> tuple[HeadlessBackend, dict[str, TrackRecord], dict]:
    """A ten-track review holding Ghostbusters at 2 and 3 and, with two pairs, Powerless at 6 and 7."""
    backend, records = library(tmp_path)
    result = backend.execute("prep.generate", {"targetTrackCount": 10})
    assert [track["title"] for track in result["tracks"]] == [f"Track {index}" for index in range(10)]
    result = swapped(backend, result, 2, records["Ghostbusters"])
    result = swapped(backend, result, 3, records["Ghostbusters (kwikMIX by DJ X)"])
    if pairs == 2:
        result = swapped(backend, result, 6, records["Powerless"])
        result = swapped(backend, result, 7, records["Powerless Powerless"])
    return backend, records, result


def test_details_name_the_repeated_rows(tmp_path: Path) -> None:
    _, records, result = with_repeats(tmp_path)
    assert result["duplicateGroups"] == [
        {
            "positions": [2, 3],
            "trackIds": [tid(records["Ghostbusters"]), tid(records["Ghostbusters (kwikMIX by DJ X)"])],
        },
        {"positions": [6, 7], "trackIds": [tid(records["Powerless"]), tid(records["Powerless Powerless"])]},
    ]


def test_candidates_offer_three_ranked_tracks_with_metadata_and_the_changed_scores(tmp_path: Path) -> None:
    backend, records, result = with_repeats(tmp_path, pairs=1)
    target = result["tracks"][2]["id"]
    history = list(backend.review_actions.history)
    offered = backend.execute("review.candidates", {"reviewId": result["reviewId"], "trackId": target})
    assert offered["reviewId"] == result["reviewId"]
    assert offered["trackId"] == target
    assert offered["position"] == 3
    assert offered["message"] == PREVIEW_MESSAGE
    assert len(offered["candidates"]) == 3
    listed = set(ids(result))
    library_tracks = {tid(record): record for record in records.values()}
    scores = result["transitionScores"]
    for candidate in offered["candidates"]:
        track = candidate["track"]
        assert track["id"] in library_tracks and track["id"] not in listed
        record = library_tracks[track["id"]]
        # Never another version of the song the row repeats.
        assert "Ghostbusters" not in (record.title or "")
        assert (track["title"], track["artist"], track["bpm"], track["key"], track["energy"], track["duration"]) == (
            record.title,
            record.artist,
            record.bpm,
            record.camelot_key,
            record.energy_level,
            record.duration,
        )
        assert [(item["from"], item["to"], item["before"]) for item in candidate["transitions"]] == [
            (2, 3, scores[1]),
            (3, 4, scores[2]),
        ]
        assert candidate["removesDuplicate"] is True
        assert candidate["duplicatesRemoved"] == 1
    # Best fit first: the summed after-scores never increase down the list.
    fits = [sum(item["after"] for item in candidate["transitions"]) for candidate in offered["candidates"]]
    assert fits == sorted(fits, reverse=True)
    # Looking is read-only: the same revision, the same history.
    assert backend.review_id == result["reviewId"]
    assert list(backend.review_actions.history) == history


def test_using_a_candidate_changes_only_the_two_adjacent_transitions(tmp_path: Path) -> None:
    backend, _, result = with_repeats(tmp_path, pairs=1)
    target = result["tracks"][2]["id"]
    offered = backend.execute("review.candidates", {"reviewId": result["reviewId"], "trackId": target})
    choice = offered["candidates"][1]
    applied = backend.execute(
        "review.swap", {"reviewId": result["reviewId"], "trackId": target, "replacementTrackId": choice["track"]["id"]}
    )
    before, after = result["transitionScores"], applied["transitionScores"]
    assert [item["after"] for item in choice["transitions"]] == [after[1], after[2]]
    assert [index for index, (old, new) in enumerate(zip(before, after, strict=True)) if old != new] <= [1, 2]
    assert [old for index, old in enumerate(before) if index not in (1, 2)] == [
        new for index, new in enumerate(after) if index not in (1, 2)
    ]
    assert applied["duplicateGroups"] == []


def test_resolve_duplicates_keeps_the_first_of_each_group_in_one_undoable_step(tmp_path: Path) -> None:
    backend, records, result = with_repeats(tmp_path)
    before = ids(result)
    resolved = backend.execute("review.resolve_duplicates", {"reviewId": result["reviewId"]})
    after = ids(resolved)
    assert resolved["duplicates"] == {"replaced": 2, "kept": []}
    assert resolved["duplicateGroups"] == []
    assert after[1] == tid(records["Ghostbusters"]) and after[5] == tid(records["Powerless"])
    assert [index for index, (old, new) in enumerate(zip(before, after, strict=True)) if old != new] == [2, 6]
    spares = {tid(record) for title, record in records.items() if title.startswith("Spare")}
    assert {after[2], after[6]} <= spares
    assert resolved["reviewId"] != result["reviewId"]
    assert resolved["canUndo"] is True
    undone = backend.execute("review.undo", {"reviewId": resolved["reviewId"]})
    assert ids(undone) == before
    assert undone["duplicateGroups"] == result["duplicateGroups"]


def test_resolve_duplicates_on_a_list_without_repeats_is_refused_and_changes_nothing(tmp_path: Path) -> None:
    backend, _ = library(tmp_path)
    result = backend.execute("prep.generate", {"targetTrackCount": 10})
    with pytest.raises(BackendError) as refused:
        backend.execute("review.resolve_duplicates", {"reviewId": result["reviewId"]})
    assert refused.value.code == "no_duplicates"
    assert backend.review_id == result["reviewId"]
    assert backend.review_actions.history == []


def test_the_single_comparison_speaks_spanish(tmp_path: Path) -> None:
    backend, _, result = with_repeats(tmp_path, pairs=1)
    comparison = backend.execute(
        "review.compare", {"reviewId": result["reviewId"], "trackId": result["tracks"][2]["id"]}
    )
    assert comparison["available"] is True
    assert comparison["message"] == PREVIEW_MESSAGE
