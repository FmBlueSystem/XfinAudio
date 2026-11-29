"""Verifier probes for T5/S3: review.candidates and review.resolve_duplicates."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from tests.test_review_candidates import ids, library, swapped, tid, with_repeats
from xfinaudio.headless.common import BackendError
from xfinaudio.quality.duplicate_tracks import find_duplicate_groups

VOLATILE = {"reviewId", "canUndo", "canRedo", "planId"}


def store_hash(backend) -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(backend.data_dir).rglob("*")):
        if path.is_file():
            digest.update(str(path).encode() + path.read_bytes())
    return digest.hexdigest()


def stable(details: dict) -> dict:
    return {key: value for key, value in details.items() if key not in VOLATILE}


def candidates(backend, result, position):
    return backend.execute(
        "review.candidates", {"reviewId": backend.review_id, "trackId": result["tracks"][position - 1]["id"]}
    )


@pytest.mark.parametrize("position", [1, 2, 3, 5, 10])
def test_s3_candidate_scores_equal_what_swap_stores_for_every_offer(tmp_path: Path, position: int) -> None:
    backend, records, result = with_repeats(tmp_path, pairs=1)
    by_id = {tid(record): record for record in records.values()}
    offered = candidates(backend, result, position)
    assert 1 <= len(offered["candidates"]) <= 3
    listed = [by_id[track_id] for track_id in ids(result)]
    others = [track for index, track in enumerate(listed) if index != position - 1]
    expected_transitions = [t for t in (position - 1, position) if 1 <= t < len(listed)]
    for candidate in offered["candidates"]:
        entering = by_id[candidate["track"]["id"]]
        assert not any(find_duplicate_groups([entering, other]) for other in others)
        assert [item["from"] for item in candidate["transitions"]] == expected_transitions
        base_id = backend.review_id
        applied = backend.execute(
            "review.swap",
            {
                "reviewId": base_id,
                "trackId": result["tracks"][position - 1]["id"],
                "replacementTrackId": entering and candidate["track"]["id"],
            },
        )
        for item in candidate["transitions"]:
            assert item["before"] == result["transitionScores"][item["from"] - 1]
            assert item["after"] == applied["transitionScores"][item["from"] - 1]
        backend.execute("review.undo", {"reviewId": applied["reviewId"]})


def test_s3_candidates_never_offer_a_version_of_a_listed_track_even_when_it_ranks_best(tmp_path: Path) -> None:
    backend, records, result = with_repeats(tmp_path, pairs=2)
    # Every unlisted library track except the spares is a version of a listed one (the
    # second members were swapped in), so at most the spares may be offered.
    spares = {tid(record) for title, record in records.items() if title.startswith("Spare")}
    for position in range(1, 11):
        offered = candidates(backend, result, position)
        assert len(offered["candidates"]) <= 3
        assert {c["track"]["id"] for c in offered["candidates"]} <= spares | {
            tid(r) for t, r in records.items() if t.startswith("Track")
        }
        assert not {c["track"]["id"] for c in offered["candidates"]} & set(ids(result))


def test_s3_candidates_apply_nothing(tmp_path: Path) -> None:
    backend, _, result = with_repeats(tmp_path, pairs=1)
    before = backend.execute("review.details", {"reviewId": backend.review_id})
    state = (
        backend.review_id,
        list(backend.review_actions.history),
        list(backend.review_actions.future),
        dict(backend.review_actions.offers),
        backend.review_actions.removed,
        store_hash(backend),
    )
    for position in range(1, 11):
        candidates(backend, result, position)
    after = backend.execute("review.details", {"reviewId": backend.review_id})
    assert after == before
    assert state == (
        backend.review_id,
        list(backend.review_actions.history),
        list(backend.review_actions.future),
        dict(backend.review_actions.offers),
        backend.review_actions.removed,
        store_hash(backend),
    )


def test_s3_candidates_refuse_bad_input_without_change(tmp_path: Path) -> None:
    backend, _, result = with_repeats(tmp_path, pairs=1)
    digest = store_hash(backend)
    for params, code in [
        ({"reviewId": backend.review_id, "trackId": "nope"}, "invalid_params"),
        ({"reviewId": backend.review_id}, "invalid_params"),
        ({"reviewId": backend.review_id, "trackId": result["tracks"][0]["id"], "x": 1}, "invalid_params"),
    ]:
        with pytest.raises(BackendError) as refused:
            backend.execute("review.candidates", params)
        assert refused.value.code == code
    assert store_hash(backend) == digest


def test_s3_resolve_two_groups_one_step_and_undo_restores_exactly(tmp_path: Path) -> None:
    backend, records, result = with_repeats(tmp_path, pairs=2)
    before = backend.execute("review.details", {"reviewId": backend.review_id})
    depth = len(backend.review_actions.history)
    resolved = backend.execute("review.resolve_duplicates", {"reviewId": backend.review_id})
    assert resolved["duplicates"]["replaced"] == 2 and resolved["duplicateGroups"] == []
    assert len(backend.review_actions.history) == depth + 1
    undone = backend.execute("review.undo", {"reviewId": resolved["reviewId"]})
    assert stable(undone) == stable(before)
    assert undone["canRedo"] is True
    redone = backend.execute("review.redo", {"reviewId": undone["reviewId"]})
    assert ids(redone) == ids(resolved)


def test_s3_resolve_without_repeats_changes_no_stored_byte(tmp_path: Path) -> None:
    backend, _ = library(tmp_path)
    backend.execute("prep.generate", {"targetTrackCount": 10})
    digest, review_id = store_hash(backend), backend.review_id
    with pytest.raises(BackendError) as refused:
        backend.execute("review.resolve_duplicates", {"reviewId": review_id})
    assert refused.value.code == "no_duplicates"
    assert (store_hash(backend), backend.review_id) == (digest, review_id)


def _place(backend, result, record, avoid):
    """Swap *record* into the first unprotected slot not in *avoid* (1-based)."""
    for position in range(2, 10):
        if position in avoid:
            continue
        try:
            return swapped(backend, result, position, record), position
        except BackendError:
            continue
    raise AssertionError("no slot")


def test_s3_resolve_keeps_the_opening_track_of_a_repeat_pair(tmp_path: Path) -> None:
    backend, records = library(tmp_path)
    opening = records["Ghostbusters (kwikMIX by DJ X)"]
    result = backend.execute("prep.generate", {"targetTrackCount": 10, "startTrackId": tid(opening)})
    assert result["tracks"][0]["id"] == tid(opening)
    result, position = _place(backend, result, records["Ghostbusters"], set())
    resolved = backend.execute("review.resolve_duplicates", {"reviewId": backend.review_id})
    assert resolved["tracks"][0]["id"] == tid(opening)
    assert resolved["tracks"][position - 1]["id"] != tid(records["Ghostbusters"])
    assert resolved["duplicateGroups"] == []


def test_s3_resolve_keeps_a_required_track_of_a_repeat_pair(tmp_path: Path) -> None:
    backend, records = library(tmp_path)
    required = records["Powerless Powerless"]
    result = backend.execute("prep.generate", {"targetTrackCount": 10, "requiredTrackIds": [tid(required)]})
    assert tid(required) in ids(result)
    kept_at = ids(result).index(tid(required)) + 1
    result, _ = _place(backend, result, records["Powerless"], {kept_at})
    resolved = backend.execute("review.resolve_duplicates", {"reviewId": backend.review_id})
    assert resolved["tracks"][kept_at - 1]["id"] == tid(required)
    assert tid(records["Powerless"]) not in ids(resolved)
    assert resolved["duplicateGroups"] == []


def test_s3_resolve_reports_a_group_whose_members_are_all_protected(tmp_path: Path) -> None:
    backend, records = library(tmp_path)
    a, b = records["Ghostbusters"], records["Ghostbusters (kwikMIX by DJ X)"]
    result = backend.execute(
        "prep.generate", {"targetTrackCount": 10, "startTrackId": tid(a), "requiredTrackIds": [tid(b)]}
    )
    listed = ids(result)
    if tid(b) not in listed:
        pytest.skip("generation dropped the required repeat")
    result, _ = _place(backend, result, records["Powerless"], {listed.index(tid(b)) + 1})
    result, _ = _place(
        backend,
        result,
        records["Powerless Powerless"],
        {listed.index(tid(b)) + 1, ids(result).index(tid(records["Powerless"])) + 1},
    )
    resolved = backend.execute("review.resolve_duplicates", {"reviewId": backend.review_id})
    assert resolved["duplicates"]["replaced"] == 1
    assert [item["reason"] for item in resolved["duplicates"]["kept"]] == ["protected"]
    assert tid(a) in ids(resolved) and tid(b) in ids(resolved)
