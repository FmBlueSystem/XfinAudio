"""Deterministic repeated-track detection for generated playlists.

Layer-neutral and read-only: groups `TrackRecord` values that are likely the
same song or the same recording, so the DJ readiness report can flag repeats
advisory-style (`needs_review`, never `blocked`). Two rules:

- **Rule A — same song:** two tracks have the same title and a matching
  artist after the strict candidate-pool normalizer
  (`playlist_duplicate_group_key`), which strips `[DJ Edit]`,
  `(Single Version)`, `Mix by ...`, `feat.` credits, accents and punctuation.
  On top of that key, this module (and only this module) collapses a title
  repeated twice ("Powerless Powerless" -> "Powerless") and compares artists
  tolerantly: "and"/"y" are ignored like "&", and a small edit distance counts
  as the same name ("Ray Partker Jr." = "Ray Parker Jr."), see
  `_artist_edit_allowance`. Titles are never compared fuzzily, so two
  different songs of one artist never merge. See `docs/duplicate-detection.md`.
- **Rule B — same recording with damaged title metadata:** the real-world case
  where one library copy lost part of its title (e.g. `9 To 5 [DJ Edit]` vs
  `To 5 (DJ Edit)`, both Dolly Parton, 2:33, 105.02 BPM). Equal normalized
  artist (tolerant, as in rule A), duration within `DURATION_TOLERANCE_SECONDS` and BPM within
  `BPM_TOLERANCE_PERCENT` (half-time notation folds, so 52.51 ≈ 105.02) are
  treated as the same recording when one normalized title contains the other
  (`_MIN_DAMAGED_TITLE_CHARS` minimum): a damaged copy keeps the rest of the
  title, while genuinely different songs of the same tempo do not overlap.

Rule B never fires on equal normalized titles (that is rule A's job) and never
fires without both a duration and a BPM, keeping false positives rare and every
group explainable to the DJ.
"""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from xfinaudio.library.duplicate_grouping import (
    normalize_artist_for_playlist_grouping,
    normalize_title_for_playlist_grouping,
    playlist_duplicate_group_key,
)
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.scoring import bpm_difference_percent

SAME_SONG = "misma-canción"
SAME_RECORDING = "grabación-duplicada"

DURATION_TOLERANCE_SECONDS = 2.0
BPM_TOLERANCE_PERCENT = 0.5
_MIN_DAMAGED_TITLE_CHARS = 3

_MAX_DETAIL_GROUPS = 3

# Artist edit-distance allowance, by the length of the shorter normalized name
# (spaces included). Shorter names must match exactly: "Toto" and "Tito" are
# one edit apart and are two different acts.
_ARTIST_FUZZY_MIN_CHARS = 6
_ARTIST_FUZZY_WIDE_MIN_CHARS = 12
_ARTIST_CONNECTOR_WORDS = frozenset({"and", "y"})


class DuplicateTrackGroup(BaseModel):
    """One group of likely-repeated tracks, positions are 1-based playlist order."""

    model_config = ConfigDict(frozen=True)

    positions: tuple[int, ...]
    paths: tuple[str, ...]
    titles: tuple[str, ...]
    artists: tuple[str, ...]
    reason: str


def find_duplicate_groups(tracks: Sequence[TrackRecord]) -> list[DuplicateTrackGroup]:
    """Return deterministic groups of likely-repeated tracks in playlist order."""
    parent = list(range(len(tracks)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for left in range(len(tracks)):
        for right in range(left + 1, len(tracks)):
            if _are_duplicates(tracks[left], tracks[right]):
                parent[find(right)] = find(left)

    groups: list[DuplicateTrackGroup] = []
    by_root: dict[int, list[int]] = {}
    for index in range(len(tracks)):
        by_root.setdefault(find(index), []).append(index)
    for members in by_root.values():
        if len(members) < 2:
            continue
        members.sort()
        groups.append(
            DuplicateTrackGroup(
                positions=tuple(index + 1 for index in members),
                paths=tuple(tracks[index].path for index in members),
                titles=tuple(tracks[index].title or "" for index in members),
                artists=tuple(tracks[index].artist or "" for index in members),
                reason=_group_reason(tracks, members),
            )
        )
    groups.sort(key=lambda group: group.positions[0])
    return groups


def format_duplicate_detail(groups: Sequence[DuplicateTrackGroup]) -> str:
    """Render the human-readable detail line used by the readiness check."""
    parts = [
        " ≈ ".join(f"'{title}'" for title in group.titles)
        + f" (posiciones {' y '.join(_position_words(group.positions))})"
        for group in groups[:_MAX_DETAIL_GROUPS]
    ]
    detail = f"{len(groups)} grupo(s) de posibles pistas repetidas: " + "; ".join(parts)
    hidden = len(groups) - _MAX_DETAIL_GROUPS
    if hidden > 0:
        detail += f"; y {hidden} grupo(s) más"
    return detail


def _position_words(positions: tuple[int, ...]) -> list[str]:
    """Render 1-based positions so two tracks read "1 y 2", three read "1, 2 y 3"."""
    if len(positions) <= 2:
        return [str(position) for position in positions]
    return [", ".join(str(position) for position in positions[:-1]), str(positions[-1])]


def _group_reason(tracks: Sequence[TrackRecord], members: list[int]) -> str:
    for index, left in enumerate(members):
        for right in members[index + 1 :]:
            if _same_song(tracks[left], tracks[right]):
                return SAME_SONG
    return SAME_RECORDING


def _are_duplicates(left: TrackRecord, right: TrackRecord) -> bool:
    return _same_song(left, right) or _suspected_same_recording(left, right)


def _same_song(left: TrackRecord, right: TrackRecord) -> bool:
    left_key = _same_song_key(left)
    right_key = _same_song_key(right)
    if left_key is None or right_key is None:
        return False
    return left_key[1] == right_key[1] and _artists_match(left_key[0], right_key[0])


def _same_song_key(track: TrackRecord) -> tuple[str, str] | None:
    """Return (artist, title) from the pool key, with a doubled title collapsed."""
    key = playlist_duplicate_group_key(track.title, track.artist)
    if key is None:
        return None
    return key[0], _collapse_repeated_title(key[1])


def _collapse_repeated_title(title: str) -> str:
    """Fold a title written twice ("powerless powerless") down to one copy."""
    words = title.split()
    half = len(words) // 2
    if half and len(words) % 2 == 0 and words[:half] == words[half:]:
        return " ".join(words[:half])
    return title


def _artist_comparison_form(artist: str) -> str:
    """Drop "and"/"y" connectors: "&" is already gone as punctuation."""
    return " ".join(word for word in artist.split() if word not in _ARTIST_CONNECTOR_WORDS) or artist


def _artist_edit_allowance(length: int) -> int:
    if length >= _ARTIST_FUZZY_WIDE_MIN_CHARS:
        return 2
    if length >= _ARTIST_FUZZY_MIN_CHARS:
        return 1
    return 0


def _artists_match(left: str, right: str) -> bool:
    """Compare two normalized artists, tolerating a small typo in longer names."""
    left = _artist_comparison_form(left)
    right = _artist_comparison_form(right)
    if left == right:
        return True
    allowance = _artist_edit_allowance(min(len(left), len(right)))
    if allowance == 0 or abs(len(left) - len(right)) > allowance:
        return False
    return _edit_distance(left, right) <= allowance


def _edit_distance(left: str, right: str) -> int:
    """Plain Levenshtein distance (insert, delete, substitute all cost 1)."""
    previous = list(range(len(right) + 1))
    for row, left_char in enumerate(left, start=1):
        current = [row]
        for column, right_char in enumerate(right, start=1):
            current.append(
                min(
                    previous[column] + 1,
                    current[column - 1] + 1,
                    previous[column - 1] + (left_char != right_char),
                )
            )
        previous = current
    return previous[-1]


def _suspected_same_recording(left: TrackRecord, right: TrackRecord) -> bool:
    left_artist = normalize_artist_for_playlist_grouping(left.artist or "")
    right_artist = normalize_artist_for_playlist_grouping(right.artist or "")
    if not left_artist or not right_artist:
        return False
    left_key = _same_song_key(left)
    right_key = _same_song_key(right)
    if left_key is None or right_key is None or not _artists_match(left_key[0], right_key[0]):
        return False
    left_title = normalize_title_for_playlist_grouping(left.title or "")
    right_title = normalize_title_for_playlist_grouping(right.title or "")
    if not left_title or not right_title or left_title == right_title:
        return False
    shorter, longer = sorted((left_title, right_title), key=len)
    if len(shorter) < _MIN_DAMAGED_TITLE_CHARS or shorter not in longer:
        return False
    if left.duration is None or right.duration is None:
        return False
    if abs(left.duration - right.duration) > DURATION_TOLERANCE_SECONDS:
        return False
    if left.bpm is None or right.bpm is None:
        return False
    return bpm_difference_percent(left.bpm, right.bpm) <= BPM_TOLERANCE_PERCENT


__all__ = [
    "SAME_RECORDING",
    "SAME_SONG",
    "DuplicateTrackGroup",
    "find_duplicate_groups",
    "format_duplicate_detail",
]
