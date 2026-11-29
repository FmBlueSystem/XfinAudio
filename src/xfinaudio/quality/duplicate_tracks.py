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

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from xfinaudio.library.duplicate_grouping import (
    normalize_artist_for_playlist_grouping,
    normalize_title_for_playlist_grouping,
    playlist_duplicate_group_key,
)
from xfinaudio.library.models import TrackRecord
from xfinaudio.metadata.tempo import is_valid_bpm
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

# `RepeatIndex` tempo cells on the octave circle (log2 of the BPM, mod 1): two
# BPMs within BPM_TOLERANCE_PERCENT, half time folded, are at most one cell
# apart. The cells are a little wider than the tolerance so rounding at a cell
# edge can never push a matching pair two cells apart.
_TEMPO_CELL_WIDTH = math.log2(1 + BPM_TOLERANCE_PERCENT / 100) * 1.01
_TEMPO_CELLS = int(1 / _TEMPO_CELL_WIDTH)

# `RepeatIndex` duration cells are DURATION_TOLERANCE_SECONDS wide. Rule B
# compares the *rounded* difference `abs(a - b)`, which can equal the tolerance
# while the true gap is a hair above it (2.0 - 1 ulp vs 4.0), and such a pair
# lands two cells apart. Probing two cells either side covers it: the true gap
# of any rule B pair is below twice the cell width.
_DURATION_PROBE_STEPS = (-2, -1, 0, 1, 2)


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
    groups = [
        DuplicateTrackGroup(
            positions=tuple(index + 1 for index in members),
            paths=tuple(tracks[index].path for index in members),
            titles=tuple(tracks[index].title or "" for index in members),
            artists=tuple(tracks[index].artist or "" for index in members),
            reason=_group_reason(tracks, members),
        )
        for members in repeated_track_groups(tracks)
    ]
    groups.sort(key=lambda group: group.positions[0])
    return groups


def repeated_track_groups(tracks: Sequence[TrackRecord]) -> list[list[int]]:
    """Every group of two or more mutually repeated tracks, as sorted 0-based indexes.

    The one grouping the readiness check, the candidate-pool dedupe and the
    generator's edits share: a pair joins a group exactly when `tracks_repeat`
    holds, and groups close transitively. A `RepeatIndex` keeps the work near
    linear, so the full library can be grouped before the pool is cut.
    """
    parent = list(range(len(tracks)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    index = RepeatIndex()
    for position, track in enumerate(tracks):
        for earlier in index.matches(track):
            parent[find(position)] = find(earlier)
        index.add(track)
    by_root: dict[int, list[int]] = {}
    for position in range(len(tracks)):
        by_root.setdefault(find(position), []).append(position)
    return [sorted(members) for members in by_root.values() if len(members) > 1]


def tracks_repeat(left: TrackRecord, right: TrackRecord) -> bool:
    """Whether the readiness check would flag *left* and *right* as one repeated track."""
    return _signatures_repeat(_signature(left), _signature(right))


class RepeatIndex:
    """Tracks seen so far, answering which of them a new track would repeat.

    Rule A pairs always share a folded title, rule B pairs always sit within
    `DURATION_TOLERANCE_SECONDS` and `BPM_TOLERANCE_PERCENT` of each other, so a
    track is only compared with the tracks in its title bucket and in the
    nearby duration/tempo cells -- never with the whole library. The
    answer is exactly `tracks_repeat` against every added track.
    """

    def __init__(self, tracks: Sequence[TrackRecord] = ()) -> None:
        self._signatures: list[_RepeatSignature] = []
        self._buckets: dict[tuple[object, ...], list[int]] = {}
        for track in tracks:
            self.add(track)

    def add(self, track: TrackRecord) -> int:
        """Remember *track*; returns its 0-based index in insertion order."""
        signature = _signature(track)
        position = len(self._signatures)
        self._signatures.append(signature)
        for bucket in _home_buckets(signature):
            self._buckets.setdefault(bucket, []).append(position)
        return position

    def matches(self, track: TrackRecord) -> list[int]:
        """The sorted indexes of every added track that *track* repeats."""
        signature = _signature(track)
        seen: set[int] = set()
        for bucket in _probe_buckets(signature):
            seen.update(self._buckets.get(bucket, ()))
        return sorted(index for index in seen if _signatures_repeat(signature, self._signatures[index]))

    def repeats(self, track: TrackRecord) -> bool:
        """Whether *track* repeats any added track."""
        return bool(self.matches(track))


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


@dataclass(frozen=True, slots=True)
class _RepeatSignature:
    """What both rules read from one track, normalized once.

    ``artist`` and ``title`` are the pool key's, with the artist in its
    comparison form and a doubled title folded; ``None`` when the pool key is.
    ``recording_title`` is the strict title rule B compares, ``None`` when rule
    B cannot apply (no raw artist, no title, no duration or no valid BPM). A
    NaN or infinite duration counts as no duration, so it never reaches the
    duration cells.
    """

    artist: str | None
    title: str | None
    recording_title: str | None
    duration: float | None
    bpm: float | None


def _signature(track: TrackRecord) -> _RepeatSignature:
    key = _same_song_key(track)
    artist = None if key is None else _artist_comparison_form(key[0])
    title = None if key is None else key[1]
    duration = track.duration if track.duration is not None and math.isfinite(track.duration) else None
    recording_title = None
    if (
        key is not None
        and normalize_artist_for_playlist_grouping(track.artist or "")
        and duration is not None
        and track.bpm is not None
        and is_valid_bpm(track.bpm)
    ):
        recording_title = normalize_title_for_playlist_grouping(track.title or "") or None
    return _RepeatSignature(artist, title, recording_title, duration, track.bpm)


def _signatures_repeat(left: _RepeatSignature, right: _RepeatSignature) -> bool:
    """Rule A or rule B, cheapest comparisons first."""
    if left.artist is None or right.artist is None:
        return False
    if left.title == right.title:
        # Rule A. Rule B needs the same artists, so it cannot rescue a mismatch here.
        return _comparison_forms_match(left.artist, right.artist)
    return _suspected_same_recording(left, right)


def _same_song(left: TrackRecord, right: TrackRecord) -> bool:
    left_signature, right_signature = _signature(left), _signature(right)
    if left_signature.artist is None or right_signature.artist is None:
        return False
    return left_signature.title == right_signature.title and _comparison_forms_match(
        left_signature.artist, right_signature.artist
    )


def _same_song_key(track: TrackRecord) -> tuple[str, str] | None:
    """Return (artist, title) from the pool key, with a doubled title collapsed."""
    key = playlist_duplicate_group_key(track.title, track.artist)
    if key is None:
        return None
    return key[0], _collapse_repeated_title(key[1])


def _duration_cell(duration: float) -> int:
    return math.floor(duration / DURATION_TOLERANCE_SECONDS)


def _tempo_cell(bpm: float) -> int:
    """The cell of a BPM on the octave circle: half and double time share it."""
    fraction = math.log2(bpm) % 1.0
    return min(int(fraction / _TEMPO_CELL_WIDTH), _TEMPO_CELLS - 1)


def _home_buckets(signature: _RepeatSignature) -> list[tuple[object, ...]]:
    if signature.artist is None:
        return []
    buckets: list[tuple[object, ...]] = [("title", signature.title)]
    if signature.recording_title is not None:
        assert signature.duration is not None and signature.bpm is not None
        buckets.append(("cell", _duration_cell(signature.duration), _tempo_cell(signature.bpm)))
    return buckets


def _probe_buckets(signature: _RepeatSignature) -> list[tuple[object, ...]]:
    if signature.artist is None:
        return []
    buckets: list[tuple[object, ...]] = [("title", signature.title)]
    if signature.recording_title is not None:
        assert signature.duration is not None and signature.bpm is not None
        duration, tempo = _duration_cell(signature.duration), _tempo_cell(signature.bpm)
        for duration_step in _DURATION_PROBE_STEPS:
            for tempo_step in (-1, 0, 1):
                buckets.append(("cell", duration + duration_step, (tempo + tempo_step) % _TEMPO_CELLS))
    return buckets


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
    return _comparison_forms_match(_artist_comparison_form(left), _artist_comparison_form(right))


def _comparison_forms_match(left: str, right: str) -> bool:
    """`_artists_match` on names already in their comparison form."""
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


def _suspected_same_recording(left: _RepeatSignature, right: _RepeatSignature) -> bool:
    if left.recording_title is None or right.recording_title is None or left.recording_title == right.recording_title:
        return False
    assert left.duration is not None and right.duration is not None
    assert left.bpm is not None and right.bpm is not None
    if abs(left.duration - right.duration) > DURATION_TOLERANCE_SECONDS:
        return False
    if bpm_difference_percent(left.bpm, right.bpm) > BPM_TOLERANCE_PERCENT:
        return False
    shorter, longer = sorted((left.recording_title, right.recording_title), key=len)
    if len(shorter) < _MIN_DAMAGED_TITLE_CHARS or shorter not in longer:
        return False
    assert left.artist is not None and right.artist is not None
    return _comparison_forms_match(left.artist, right.artist)


__all__ = [
    "SAME_RECORDING",
    "SAME_SONG",
    "DuplicateTrackGroup",
    "RepeatIndex",
    "find_duplicate_groups",
    "format_duplicate_detail",
    "repeated_track_groups",
    "tracks_repeat",
]
