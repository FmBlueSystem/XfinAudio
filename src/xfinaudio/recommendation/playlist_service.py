"""Playlist recommendation service combining strategy policy, controls, and sequencing."""

from __future__ import annotations

import contextlib
import math
import re
import time
from collections.abc import Callable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from functools import cache

from pydantic import BaseModel, ConfigDict

from xfinaudio.audio.loudness import is_complete_measurement
from xfinaudio.audio.spectral_profile import ColorName, SpectralProfile
from xfinaudio.library.models import TrackRecord
from xfinaudio.metadata.tempo import is_valid_bpm
from xfinaudio.quality.duplicate_tracks import RepeatIndex
from xfinaudio.recommendation.bpm_band import anchored_band, exceeds_set_drift, set_drift
from xfinaudio.recommendation.controls import AppliedControls, DJControls, apply_controls, preserved_control_paths
from xfinaudio.recommendation.energy_arc import traces_an_arc
from xfinaudio.recommendation.loudness_policy import DEFAULT_LOUDNESS_BAND, LoudnessBand
from xfinaudio.recommendation.optimizer import recommend_sequence
from xfinaudio.recommendation.scoring import (
    ScoringWeights,
    TransitionScore,
    TransitionScoringConfig,
    bpm_difference_percent,
    bpm_gate_difference_percent,
    score_transition,
    transition_scoring_config,
)
from xfinaudio.recommendation.strategies import (
    PlaylistStrategy,
    StrategyName,
    StrategyRegistry,
    default_strategy_registry,
)

MAX_ADJACENT_BPM_DIFFERENCE_PERCENT = 3.0
# One allowance for every pass of a `recommend_playlist` call (S8). Generous next
# to a real pass -- a whole three-variant prep takes about 11 s on a 10 000-track
# library -- so it only bounds a pathological call.
GENERATION_TIME_BUDGET_SECONDS = 20.0
GENERATION_TIME_BUDGET_WARNING = "Generation time budget exhausted; the narrower opening-tempo list was not fully tried"
# How many candidates the optimizer gets per slot it will fill. The set is ~15
# tracks; handing the sequencer 120 and trimming the result to 15 is the wrong
# shape of work, and it is what made a set cost seconds. Cost climbs far faster
# than quality -- measured per set: 0.035s at 30 candidates, 0.305s at 60,
# 1.65s at 90, 4.76s at 120, for mean transition scores of 0.814, 0.863, 0.883,
# 0.894. Four per slot buys the shape without the bill.
_SEQUENCING_CANDIDATES_PER_SLOT = 4
_MIN_SEQUENCING_CANDIDATES = 30
# Used when the caller names no set length. `prep_copilot` is the one that does
# this, and it sequences three variants for the DJ to skim rather than one set
# to play, so it is bought at the cheap end of the cost curve: 0.035s per
# sequence against 0.305s at 60, for 0.814 mean transition quality against
# 0.863.
_UNBOUNDED_SEQUENCING_CANDIDATES = 30
# Calibration-provisional proximity bounds applied to EVERY dominant-color label.
# `_dominant_color()` classifies by crossing per-band thresholds that are
# unbounded above, so RED/GREEN/BLUE labels are at least as dispersed as MIXED
# (the ELSE of those thresholds); label equality alone constrains none of them.
# For any anchor colour, both colour strategies additionally require each generated
# candidate to sit within a bounded anchor-relative distance on RGB ratios (L1),
# spectral centroid (relative delta), and rolloff (relative delta). The names are
# colour-neutral because the gate no longer applies to MIXED only. Only the RULE
# SHAPE is normative; these literal magnitudes are PROVISIONAL pending listening
# calibration and are isolated here so a post-calibration change touches only
# these definitions, never the rule.
COLOR_RGB_L1_MAX = 0.08
COLOR_CENTROID_REL_MAX = 0.15
COLOR_ROLLOFF_REL_MAX = 0.15

# The engine's own account of a set that came out shorter than the count the DJ
# asked for. A set that grows has to restate this line, not keep the old one.
_SHORTFALL_WARNING = re.compile(r"^Track count shortfall: selected (\d+) of (\d+) requested tracks$")

# One growth step prices every allowed (candidate, gap) pair, so an unbounded
# pool makes a step cost more than the whole set is worth. The stage therefore
# keeps the candidates nearest in tempo to the list: spread through a real
# library, the remote tempos are the pairs the beatmatch gate would reject next.
_EXTEND_BPM_NEIGHBOUR_LIMIT = 150

# S2: an interior pair mends a weak stretch when the transition it breaks is
# below this score and both of its replacement transitions reach it.
_REPAIR_SCORE_THRESHOLD = 0.5


@dataclass(frozen=True)
class _ColorGate:
    """What separates one bounded colour gate from the other.

    `same_color_energy` IS `same_color` plus one extra predicate (the candidate
    must share the anchor's exact energy level); everything else that differs
    between them is user-facing wording. Keeping the difference in data rather
    than in a second copy of the filter is what stops the two paths drifting.
    """

    strategy_name: str
    # The extra eligibility predicate: exact anchor energy.
    match_energy: bool
    # Whether a strict pool that under-fills the requested slots is worth saying.
    # Only the exact-energy strategy has a prerequisite to under-fill against.
    reports_shortage: bool
    # Wording fragments for the prerequisite / empty-pool warnings.
    missing_prerequisite: str
    exclusion_reason: str


_COLOR_GATES: dict[str, _ColorGate] = {
    "same_color": _ColorGate(
        strategy_name="same_color",
        match_energy=False,
        reports_shortage=False,
        missing_prerequisite="a colour or spectral profile",
        exclusion_reason="strict colour eligibility",
    ),
    "same_color_energy": _ColorGate(
        strategy_name="same_color_energy",
        match_energy=True,
        reports_shortage=True,
        missing_prerequisite="an energy, color, or spectral profile",
        exclusion_reason="strict color-and-exact-energy eligibility",
    ),
}
# The single shared answer to "does this strategy run the bounded colour gate?".
# Every dispatch site -- recommendation, prefilter, application candidate planning,
# desktop routing -- reads this instead of restating the strategy names.
COLOR_FILTER_STRATEGIES: frozenset[str] = frozenset(_COLOR_GATES)


@dataclass(frozen=True)
class _EditPool:
    """The generation-time eligibility chain an edit's candidates still pass.

    A replacement and a growth read the same snapshot, so the two edits can never
    disagree about which tracks they are allowed to introduce.
    """

    recommendation: PlaylistRecommendation
    candidates: list[TrackRecord]
    preserved: set[str]
    excluded: AbstractSet[str]
    controls: DJControls


class ReplacementPolicy(BaseModel):
    """Bounded generation-time eligibility snapshot; never rebound during edits."""

    model_config = ConfigDict(frozen=True)

    energy_anchor: int | None = None
    genre: str | None = None  # None retains the original no-filter/fallback decision.
    color_anchor_path: str | None = None
    color_anchor_energy: int | None = None
    color_anchor_profile: SpectralProfile | None = None
    loudness_band: LoudnessBand = DEFAULT_LOUDNESS_BAND


class PlaylistRecommendation(BaseModel):
    """Product-level playlist recommendation returned to desktop callers."""

    model_config = ConfigDict(frozen=True)

    ordered_tracks: list[TrackRecord]
    transition_scores: list[TransitionScore]
    strategy: PlaylistStrategy
    warnings: list[str]
    applied_controls: dict[str, object]
    optimizer: str
    total_score: float
    replacement_policy: ReplacementPolicy | None = None


def _rescored(
    recommendation: PlaylistRecommendation,
    ordered_tracks: list[TrackRecord],
    spectral_cohesion: float,
) -> PlaylistRecommendation:
    """The recommendation carrying *ordered_tracks*, with honest adjacency scores.

    Every edit that puts a different order on screen goes through here: the
    scores the optimizer computed describe the order it chose, and carrying them
    forward would show seams that no longer exist.
    """
    scoring_config = transition_scoring_config(recommendation.strategy.weights, spectral_cohesion=spectral_cohesion)
    transition_scores = _score_ordered_tracks(ordered_tracks, scoring_config)
    return recommendation.model_copy(
        update={
            "ordered_tracks": ordered_tracks,
            "transition_scores": transition_scores,
            "total_score": sum(score.total_score for score in transition_scores),
        }
    )


def recommendation_without_paths(
    recommendation: PlaylistRecommendation,
    removed_paths: frozenset[str],
    *,
    spectral_cohesion: float = 0.0,
) -> PlaylistRecommendation:
    """Return a recommendation with removed tracks and honest adjacency scores."""
    if not removed_paths:
        return recommendation
    ordered_tracks = [track for track in recommendation.ordered_tracks if track.path not in removed_paths]
    if len(ordered_tracks) == len(recommendation.ordered_tracks):
        return recommendation
    return _rescored(recommendation, ordered_tracks, spectral_cohesion)


def recommendation_inserted(
    recommendation: PlaylistRecommendation,
    track: TrackRecord,
    position: int,
    *,
    spectral_cohesion: float = 0.0,
) -> PlaylistRecommendation:
    """Put one library track at *position* (1-based) and rescore every adjacency.

    The DJ chose the track and the slot, so this adds no eligibility policy of
    its own: the caller decides which track may join the list and which slots are
    open, and this only places it and re-prices the order it leaves behind. A
    track the list already holds, or a position outside ``1..N+1``, is a caller bug
    -- honouring it would duplicate or lose a track -- so the recommendation is
    returned unchanged.
    """
    ordered = list(recommendation.ordered_tracks)
    if any(item.path == track.path for item in ordered) or not 1 <= position <= len(ordered) + 1:
        return recommendation
    return _rescored(
        recommendation,
        [*ordered[: position - 1], track, *ordered[position - 1 :]],
        spectral_cohesion,
    )


def recommendation_swapped(
    recommendation: PlaylistRecommendation,
    removed_path: str,
    replacement: TrackRecord,
    *,
    spectral_cohesion: float = 0.0,
) -> PlaylistRecommendation:
    """Replace one listed track with a chosen library track at the same position.

    This is the removal of ``removed_path`` and the insertion of *replacement* in
    its slot as one edit, so the neighbours are re-priced once for the order that
    results. An unknown path, or a replacement the list already holds, is a caller
    bug and the recommendation is returned unchanged.
    """
    paths = [track.path for track in recommendation.ordered_tracks]
    if removed_path not in paths or any(track.path == replacement.path for track in recommendation.ordered_tracks):
        return recommendation
    index = paths.index(removed_path)
    ordered = [*recommendation.ordered_tracks[:index], replacement, *recommendation.ordered_tracks[index + 1 :]]
    return _rescored(recommendation, ordered, spectral_cohesion)


def insertion_positions(
    recommendation: PlaylistRecommendation,
    reserved_paths: AbstractSet[str] = frozenset(),
) -> list[int]:
    """The 1-based positions a new track may be put at, without breaking the controls.

    The rules are the extension's own: nothing goes before a protected opening
    track, after a protected closing track or inside the manual prefix, because
    each of those would silently move a track the DJ pinned. ``reserved_paths``
    adds the tracks the caller has to protect beyond the set controls.
    """
    ordered = recommendation.ordered_tracks
    controls = DJControls.model_validate(recommendation.applied_controls)
    preserved = (preserved_control_paths(controls) | set(reserved_paths)) - controls.excluded_paths
    manual_prefix_length = _manual_prefix_length(ordered, controls)
    return [gap + 1 for gap, _, _ in _allowed_gaps(ordered, preserved, manual_prefix_length)]


def recommendation_reordered(
    recommendation: PlaylistRecommendation,
    ordered_paths: list[str],
    *,
    spectral_cohesion: float = 0.0,
) -> PlaylistRecommendation:
    """Return a recommendation following *ordered_paths*, with honest adjacency scores.

    The DJ can move tracks by hand before exporting, and the order they leave
    behind is what gets written to the crate. Carrying the optimizer's original
    scores forward would show seams that no longer exist, so every adjacency is
    rescored against the new order.

    *ordered_paths* must be a permutation of the current tracks. Anything else
    is a caller bug -- honouring it would silently drop or invent tracks, and
    the exported crate would not match what the screen showed -- so the
    recommendation is returned unchanged. Removal has its own operation,
    `recommendation_without_paths`.
    """
    current = [track.path for track in recommendation.ordered_tracks]
    if ordered_paths == current:
        return recommendation
    if sorted(ordered_paths) != sorted(current):
        return recommendation

    by_path = {track.path: track for track in recommendation.ordered_tracks}
    ordered_tracks = [by_path[path] for path in ordered_paths]
    return _rescored(recommendation, ordered_tracks, spectral_cohesion)


def recommendation_with_replacement(
    recommendation: PlaylistRecommendation,
    removed_path: str,
    candidates: list[TrackRecord],
    *,
    spectral_cohesion: float = 0.0,
    locked_paths: frozenset[str] = frozenset(),
    excluded_paths: frozenset[str] = frozenset(),
    loudness_band: LoudnessBand | None = None,
) -> PlaylistRecommendation:
    """Replace a removed track with the best-fitting candidate at the same slot.

    The candidate maximizing the summed transition score against the slot's
    neighbors wins; adjacency scores are recomputed for the whole order. Falls
    back to plain removal when no candidate is eligible. Eligibility retains the
    generation-time policy even after anchors disappear. Current locks/exclusions
    are additive; exclusions always win and never rebind the original anchors.
    An explicit loudness band overrides only that setting for this edit.
    """
    paths = [item.path for item in recommendation.ordered_tracks]
    if removed_path not in paths:
        return recommendation
    recommendation, ranked, scoring_config = _ranked_replacements(
        recommendation,
        removed_path,
        candidates,
        spectral_cohesion=spectral_cohesion,
        locked_paths=locked_paths,
        excluded_paths=excluded_paths,
        loudness_band=loudness_band,
    )
    if not ranked:
        return recommendation_without_paths(
            recommendation, frozenset({removed_path}), spectral_cohesion=spectral_cohesion
        )
    replacement = ranked[0]
    index = paths.index(removed_path)
    remaining = [item for item in recommendation.ordered_tracks if item.path != removed_path]
    ordered_tracks = [*remaining[:index], replacement, *remaining[index:]]
    transition_scores = _score_ordered_tracks(ordered_tracks, scoring_config)
    return recommendation.model_copy(
        update={
            "ordered_tracks": ordered_tracks,
            "transition_scores": transition_scores,
            "total_score": sum(score.total_score for score in transition_scores),
        }
    )


def ranked_replacements(
    recommendation: PlaylistRecommendation,
    removed_path: str,
    candidates: list[TrackRecord],
    *,
    spectral_cohesion: float = 0.0,
    locked_paths: frozenset[str] = frozenset(),
    excluded_paths: frozenset[str] = frozenset(),
    loudness_band: LoudnessBand | None = None,
) -> list[TrackRecord]:
    """Every track `recommendation_with_replacement` could put in the slot, best fit first.

    The eligibility and the slot fit are that edit's own, so the first entry is
    exactly the replacement it would choose; equal fits keep the pool's order.
    An unknown path has no slot and no candidates.
    """
    if removed_path not in {item.path for item in recommendation.ordered_tracks}:
        return []
    _, ranked, _ = _ranked_replacements(
        recommendation,
        removed_path,
        candidates,
        spectral_cohesion=spectral_cohesion,
        locked_paths=locked_paths,
        excluded_paths=excluded_paths,
        loudness_band=loudness_band,
    )
    return ranked


def _ranked_replacements(
    recommendation: PlaylistRecommendation,
    removed_path: str,
    candidates: list[TrackRecord],
    *,
    spectral_cohesion: float,
    locked_paths: frozenset[str],
    excluded_paths: frozenset[str],
    loudness_band: LoudnessBand | None,
) -> tuple[PlaylistRecommendation, list[TrackRecord], TransitionScoringConfig]:
    """The edit pool's recommendation, its eligible candidates by slot fit, and the scoring."""
    paths = [item.path for item in recommendation.ordered_tracks]
    playlist_paths = set(paths)
    pool = _edit_pool(
        recommendation,
        candidates,
        locked_paths=locked_paths,
        excluded_paths=excluded_paths,
        loudness_band=loudness_band,
        prefer_genre=True,
    )
    recommendation, candidates, excluded = pool.recommendation, pool.candidates, pool.excluded
    index = paths.index(removed_path)
    left_neighbor = recommendation.ordered_tracks[index - 1] if index > 0 else None
    right_neighbor = recommendation.ordered_tracks[index + 1] if index + 1 < len(paths) else None
    eligible = [
        candidate
        for candidate in candidates
        if candidate.path not in playlist_paths
        and candidate.path not in excluded
        and candidate.metadata_status == "complete"
        and _beats_neighbours(candidate, (left_neighbor, right_neighbor))
    ]
    scoring_config = transition_scoring_config(recommendation.strategy.weights, spectral_cohesion=spectral_cohesion)
    # A stable sort on the negated fit keeps the first of equal fits first, exactly the
    # candidate `max` picked before this ranking existed.
    ranked = sorted(
        eligible, key=lambda candidate: -_slot_fit(candidate, left_neighbor, right_neighbor, scoring_config)
    )
    return recommendation, ranked, scoring_config


def recommendation_extended(
    recommendation: PlaylistRecommendation,
    candidates: list[TrackRecord],
    target_count: int,
    *,
    spectral_cohesion: float = 0.0,
    in_genre_paths: frozenset[str] | None = None,
    locked_paths: frozenset[str] = frozenset(),
    excluded_paths: frozenset[str] = frozenset(),
    loudness_band: LoudnessBand | None = None,
) -> tuple[PlaylistRecommendation, int]:
    """Grow the set toward *target_count* through the best candidate and gap pairs.

    One track is added at a time. Every allowed pair of candidate and gap --
    between two neighbours, or at either end -- is priced, and the step takes the
    pair whose weakest new transition is the highest; ties go to the pair that
    moves the sum of transition scores furthest in the list's favour (the new
    transitions minus the one the pair breaks). Choosing the gap of the first
    candidate in pool order instead is what let a weak track in after a good
    opening: it summed well there and ruined the transition it sat on. Only the
    candidates nearest in tempo to the list are priced at each stage, so a large
    library costs a bounded step. The tracks already in the list keep their
    relative order.

    A step first looks for a repair: an allowed interior pair that breaks a
    transition weaker than 0.5 while both of its new transitions reach 0.5.
    When one exists, the best repair wins -- highest weakest new transition,
    ties to the weakest broken transition -- so weak stretches are mended before
    the set grows at its tail. Otherwise the pricing above applies unchanged.

    ``in_genre_paths`` names the candidates the current variant's genre filter
    allows. Those are used first; only when they run out does the rest of the
    library follow, and the returned count says how many added tracks came from
    outside that filter. It is a preference because widening is the point of
    this edit, unlike a replacement, which stays inside the set's genre.

    Eligibility is the replacement's chain: complete metadata, passing the same
    strategy filters, not excluded, never a repeat of a listed song (the
    readiness check's repeat rule, T11) and beatmatchable into at least one allowed gap.
    On top of the engine's key, one song joins the list once: a candidate is
    skipped when it shares the act of a listed (or already added) track and one
    title is a prefix of the other once bracketed text and every non-alphanumeric
    character are gone -- see `_same_song_key`, which is what stops «Funkytown»
    of «Funky Town (Extended Version)» and «Funky Town Vm Short Edit».
    Nothing is inserted before a protected opening track, after a protected
    closing track or inside the manual prefix. The result is rescored, and the
    engine's track-count shortfall line is restated for the new length.

    The opening-tempo guard generation uses holds here too (S8): a grown list
    readiness accepts is returned exactly as above. Only when readiness would
    flag its «Rango de BPM» is it grown again with the candidates inside the
    15 % band around the list's opening tried first (`bpm_band.anchored_band`),
    the rest of the pool still following when they run out. That list is kept
    only when it is no shorter -- as many tracks, no fewer known minutes, no
    more untimed tracks -- and narrower (`_band_is_worth_it`).

    Returns the grown recommendation and how many added tracks came from outside
    ``in_genre_paths``. A set that cannot grow is returned unchanged with ``0``.
    """
    ordered = list(recommendation.ordered_tracks)
    if target_count <= len(ordered):
        return recommendation, 0

    pool = _edit_pool(
        recommendation,
        candidates,
        locked_paths=locked_paths,
        excluded_paths=excluded_paths,
        loudness_band=loudness_band,
        prefer_genre=False,
    )
    recommendation = pool.recommendation
    present = {track.path for track in ordered}
    in_genre_pool = [
        candidate
        for candidate in pool.candidates
        if (in_genre_paths is None or candidate.path in in_genre_paths)
        and candidate.path not in present
        and candidate.path not in pool.excluded
        and candidate.metadata_status == "complete"
    ]
    outside_pool = [
        candidate
        for candidate in pool.candidates
        if in_genre_paths is not None
        and candidate.path not in in_genre_paths
        and candidate.path not in present
        and candidate.path not in pool.excluded
        and candidate.metadata_status == "complete"
    ]
    scoring_config = transition_scoring_config(recommendation.strategy.weights, spectral_cohesion=spectral_cohesion)
    cache: dict[tuple, TransitionScore] = {}
    manual_prefix_length = _manual_prefix_length(ordered, pool.controls)

    def grow(tiers: list[tuple[list[TrackRecord], bool]]) -> tuple[list[TrackRecord], int]:
        return _grown(ordered, target_count, tiers, pool.preserved, manual_prefix_length, scoring_config, cache)

    grown_tracks, added_outside = grow([(in_genre_pool, False), (outside_pool, True)])
    if len(grown_tracks) == len(ordered):
        return recommendation, 0
    band = _edit_band(ordered, [*in_genre_pool, *outside_pool], grown_tracks)
    if band is not None:
        banded_tracks, banded_outside = grow(
            [
                # The band outranks the genre filter here (S8): trying in-genre tracks
                # outside the band before outside-genre ones inside it kept only about
                # a third of the narrowing on a real library (help-5).
                ([track for track in in_genre_pool if track.path in band], False),
                ([track for track in outside_pool if track.path in band], True),
                (in_genre_pool, False),
                (outside_pool, True),
            ]
        )
        if _band_is_worth_it(banded_tracks, grown_tracks, None):
            grown_tracks, added_outside = banded_tracks, banded_outside
    ordered = grown_tracks

    transition_scores = _score_ordered_tracks(ordered, scoring_config)
    grown = recommendation.model_copy(
        update={
            "ordered_tracks": ordered,
            "transition_scores": transition_scores,
            "total_score": sum(score.total_score for score in transition_scores),
            "warnings": rewrite_shortfall_warnings(recommendation.warnings, len(ordered)),
        }
    )
    return grown, added_outside


def _grown(
    listed_tracks: list[TrackRecord],
    target_count: int,
    tiers: list[tuple[list[TrackRecord], bool]],
    preserved: set[str],
    manual_prefix_length: int,
    scoring_config: TransitionScoringConfig,
    cache: dict[tuple, TransitionScore],
) -> tuple[list[TrackRecord], int]:
    """Grow a copy of *listed_tracks* one best pair at a time (`recommendation_extended`).

    Each step tries the candidate ``tiers`` in order and takes the first that can
    place a track; a tier's flag says its tracks come from outside the genre
    filter. Returns the grown list and how many outside tracks it took.
    """
    ordered = list(listed_tracks)
    present = {track.path for track in ordered}
    listed = RepeatIndex(ordered)
    same_song_keys = [key for track in ordered if (key := _same_song_key(track)) is not None]
    added_outside = 0
    while len(ordered) < target_count:
        placement: tuple[TrackRecord, int] | None = None
        from_outside = False
        for tier, outside in tiers:
            placement = _best_extension(
                _usable(tier, present, listed, same_song_keys),
                ordered,
                preserved,
                manual_prefix_length,
                scoring_config,
                cache,
            )
            if placement is not None:
                from_outside = outside
                break
        if placement is None:
            break
        candidate, gap = placement
        ordered.insert(gap, candidate)
        present.add(candidate.path)
        listed.add(candidate)
        song = _same_song_key(candidate)
        if song is not None:
            same_song_keys.append(song)
        if from_outside:
            added_outside += 1
    return ordered, added_outside


def _edit_band(
    kept: list[TrackRecord], candidates: list[TrackRecord], proposed: list[TrackRecord]
) -> frozenset[str] | None:
    """The candidates inside an edit's opening band, or ``None`` when the guard does not apply.

    It applies only when readiness would flag the *proposed* list's «Rango de
    BPM». The band is anchored on the first track of *kept* with a valid tempo --
    the tracks the edit leaves in place, the list's own opening first -- and on
    the proposed list's opening when the edit keeps none. The window is chosen
    with the kept tracks counted, so it is the one the list already lives in.
    """
    if not exceeds_set_drift(set_drift(proposed)):
        return None
    anchor = next((track for track in [*kept, *proposed] if is_valid_bpm(track.bpm)), None)
    if anchor is None:
        return None
    kept_paths = frozenset(track.path for track in kept)
    inside = anchored_band([*kept, *candidates], float(anchor.bpm or 0.0), keep_paths=kept_paths)
    return frozenset(track.path for track in inside if track.path not in kept_paths)


def recommendation_fitted(
    recommendation: PlaylistRecommendation,
    candidates: list[TrackRecord],
    year_min: int,
    year_max: int,
    *,
    spectral_cohesion: float = 0.0,
    in_genre_paths: frozenset[str] | None = None,
    locked_paths: frozenset[str] = frozenset(),
    excluded_paths: frozenset[str] = frozenset(),
    loudness_band: LoudnessBand | None = None,
) -> PlaylistRecommendation:
    """Replace the tracks outside a release-year range, one position at a time.

    Every track of the list whose release year is unknown or outside
    ``year_min..year_max``, and that the controls do not protect, is replaced in
    place by a library track from inside the range. The list keeps its length and
    its order, and the replaced tracks leave it exactly as a hand swap would.

    Eligibility is the extension's own chain: complete metadata, not in the list,
    not excluded, never another version of a song the list keeps, and beatmatchable
    into the slot. ``in_genre_paths`` names the candidates the current variant's
    genre filter allows; those are used first, and only when they run out does the
    rest of the library follow.

    A slot takes the candidate whose weakest transition with its two neighbours is
    the highest, and a track that entered an earlier slot of this same run is the
    neighbour its own slot is priced against. A slot with no candidate keeps its
    track, so the caller can report what stayed outside and why. The result is
    rescored; a list that needs no replacement is returned unchanged.

    The opening-tempo guard holds as in `recommendation_extended` (S8): only a
    fitted list readiness would flag for «Rango de BPM» is fitted again with the
    candidates inside the band around the first track the fit keeps tried first,
    and that list is kept only when it replaces as many tracks, is no shorter and
    is narrower.
    """
    ordered = list(recommendation.ordered_tracks)
    pool = _edit_pool(
        recommendation,
        candidates,
        locked_paths=locked_paths,
        excluded_paths=excluded_paths,
        loudness_band=loudness_band,
        prefer_genre=False,
    )
    recommendation = pool.recommendation

    def eligible(track: TrackRecord) -> bool:
        """Whether one library track may fill a slot of this run."""
        return (
            track.path not in pool.excluded
            and track.metadata_status == "complete"
            and in_year_range(track, year_min, year_max)
        )

    in_genre_pool = [
        candidate
        for candidate in pool.candidates
        if eligible(candidate) and (in_genre_paths is None or candidate.path in in_genre_paths)
    ]
    outside_pool = [
        candidate
        for candidate in pool.candidates
        if eligible(candidate) and in_genre_paths is not None and candidate.path not in in_genre_paths
    ]
    scoring_config = transition_scoring_config(recommendation.strategy.weights, spectral_cohesion=spectral_cohesion)
    cache: dict[tuple, TransitionScore] = {}
    leaving = [
        index
        for index, track in enumerate(ordered)
        if not in_year_range(track, year_min, year_max) and track.path not in pool.preserved
    ]

    def fit(tiers: list[list[TrackRecord]]) -> tuple[list[TrackRecord], int]:
        return _fitted_slots(ordered, leaving, tiers, scoring_config, cache)

    fitted_tracks, replaced = fit([in_genre_pool, outside_pool])
    if not replaced:
        return recommendation
    staying = [track for index, track in enumerate(ordered) if index not in leaving]
    band = _edit_band(staying, [*in_genre_pool, *outside_pool], fitted_tracks)
    if band is not None:
        banded_tracks, banded_replaced = fit(
            [
                # Band before genre filter, as in `recommendation_extended`.
                [track for track in in_genre_pool if track.path in band],
                [track for track in outside_pool if track.path in band],
                in_genre_pool,
                outside_pool,
            ]
        )
        if banded_replaced >= replaced and _band_is_worth_it(banded_tracks, fitted_tracks, None):
            fitted_tracks = banded_tracks
    ordered = fitted_tracks
    transition_scores = _score_ordered_tracks(ordered, scoring_config)
    return recommendation.model_copy(
        update={
            "ordered_tracks": ordered,
            "transition_scores": transition_scores,
            "total_score": sum(score.total_score for score in transition_scores),
        }
    )


def _fitted_slots(
    listed_tracks: list[TrackRecord],
    leaving: list[int],
    tiers: list[list[TrackRecord]],
    scoring_config: TransitionScoringConfig,
    cache: dict[tuple, TransitionScore],
) -> tuple[list[TrackRecord], int]:
    """Fill each *leaving* slot of a copy of *listed_tracks* from the first tier that fits it.

    Returns the fitted list and how many slots took a new track (`recommendation_fitted`).
    """
    ordered = list(listed_tracks)
    replaced = 0
    for index in leaving:
        present = {track.path for track in ordered}
        # The leaving track is not a candidate for its own slot, but the songs the rest of
        # the list keeps are still songs it may not double.
        kept = [track for position, track in enumerate(ordered) if position != index]
        listed = RepeatIndex(kept)
        same_song_keys = [key for track in kept if (key := _same_song_key(track)) is not None]
        for tier in tiers:
            chosen = _period_fit(_usable(tier, present, listed, same_song_keys), ordered, index, scoring_config, cache)
            if chosen is not None:
                ordered[index] = chosen
                replaced += 1
                break
    return ordered, replaced


def known_release_year(track: TrackRecord) -> int | None:
    """A track's release year when the library knows it, and nothing otherwise."""
    year = track.release_year
    if isinstance(year, bool) or not isinstance(year, int) or year <= 0:
        return None
    return year


def in_year_range(track: TrackRecord, year_min: int, year_max: int) -> bool:
    """Whether a track's release year is known and inside the range.

    A track whose year the library does not know is outside every range: fitting a list
    to a period cannot vouch for a track it has no year for.
    """
    year = known_release_year(track)
    return year is not None and year_min <= year <= year_max


def in_plan_period(track: TrackRecord, year_min: int | None, year_max: int | None) -> bool:
    """Whether the engine may pick a track for a plan generated with this period (S17).

    A list the DJ generated with a release period keeps it: every track the engine
    chooses afterwards -- growth, a replacement, a library search -- comes from inside
    the period the plan was made with. Either bound alone is an open range and no bound
    at all is no period, so a list generated without one behaves exactly as before. A
    track whose year the library does not know is never inside a named period, which is
    the same rule generation and the year-limited search follow.
    """
    if year_min is None and year_max is None:
        return True
    year = known_release_year(track)
    return year is not None and (year_min is None or year >= year_min) and (year_max is None or year <= year_max)


def rewrite_shortfall_warnings(warnings: list[str], selected: int) -> list[str]:
    """Restate the engine's track-count shortfall for a set that has just grown.

    A set that reaches what the DJ asked for no longer has a shortfall to
    report, so the line is dropped rather than left claiming the old length. A
    set that is still short keeps its requested count and takes the new one.
    Every other warning passes through untouched and in order.
    """
    rewritten: list[str] = []
    for warning in warnings:
        match = _SHORTFALL_WARNING.match(warning)
        if match is None:
            rewritten.append(warning)
            continue
        requested = int(match.group(2))
        if selected < requested:
            rewritten.append(f"Track count shortfall: selected {selected} of {requested} requested tracks")
    return rewritten


def _edit_pool(
    recommendation: PlaylistRecommendation,
    candidates: list[TrackRecord],
    *,
    locked_paths: frozenset[str],
    excluded_paths: frozenset[str],
    loudness_band: LoudnessBand | None,
    prefer_genre: bool,
) -> _EditPool:
    """Apply the bounded generation-time policy to an edit's candidate pool.

    ``prefer_genre`` keeps the plan's genre a hard gate, which is what a
    replacement owes the set it stays inside. Growth turns that gate into a
    preference instead: reaching the rest of the library once the genre filter
    runs out is exactly what it is for.
    """
    controls = DJControls.model_validate(recommendation.applied_controls)
    excluded = controls.excluded_paths | excluded_paths
    preserved = (preserved_control_paths(controls) | locked_paths) - excluded
    policy = recommendation.replacement_policy
    if policy is not None and loudness_band is not None:
        policy = policy.model_copy(update={"loudness_band": loudness_band})
        recommendation = recommendation.model_copy(update={"replacement_policy": policy})
    strategy = recommendation.strategy
    if policy is None and (
        strategy.energy_tolerance is not None
        or strategy.name in COLOR_FILTER_STRATEGIES
        or strategy.name == "same_genre"
        or (strategy.loudness_band and loudness_band is None)
        or controls.genre
    ):
        candidates = [candidate for candidate in candidates if candidate.path in preserved]
        warning = "Replacement policy context unavailable; only control exceptions may backfill"
        if warning not in recommendation.warnings:
            recommendation = recommendation.model_copy(update={"warnings": [*recommendation.warnings, warning]})
    effective_band = loudness_band
    if effective_band is None:
        effective_band = policy.loudness_band if policy is not None else DEFAULT_LOUDNESS_BAND
    candidates, _ = _apply_strategy_filters(
        candidates,
        strategy,
        preserved,
        effective_band,
        sort_candidates=False,
    )
    if policy is not None:
        if policy.genre is not None and prefer_genre:
            candidates = [
                candidate
                for candidate in candidates
                if candidate.path in preserved or matches_requested_genre(candidate, policy.genre)
            ]
        if strategy.name in COLOR_FILTER_STRATEGIES:
            anchor = (
                TrackRecord(
                    path=policy.color_anchor_path,
                    energy_level=policy.color_anchor_energy,
                    spectral_profile=policy.color_anchor_profile,
                )
                if policy.color_anchor_path is not None
                else None
            )
            candidates, _ = _apply_color_filter(
                candidates,
                controls,
                preserved,
                gate=_COLOR_GATES[strategy.name],
                anchor=anchor,
                resolve_when_unbound=False,
            )
        if strategy.energy_tolerance is not None and policy.energy_anchor is not None:
            candidates, _ = _apply_energy_tolerance(candidates, strategy, policy.energy_anchor, preserved)
    return _EditPool(
        recommendation=recommendation,
        candidates=candidates,
        preserved=preserved,
        excluded=excluded,
        controls=controls,
    )


# The engine's key compares whole titles, so it cannot see that «Funkytown»,
# «Funky Town (Extended Version)» and «Funky Town Vm Short Edit» are one song:
# a DJ pool names the same recording differently per file. Growth therefore
# carries a same-song rule of its own, which never touches the engine's key.
_SAME_SONG_MIN_TITLE_PREFIX = 6
_TITLE_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")


def _same_song_artist(artist: str | None) -> str:
    """An artist with case, punctuation and one leading article removed.

    Deleting punctuation rather than splitting on it is what makes "B-52's" and
    "B52s" the same act; the article is dropped because pools disagree about it
    for one and the same artist ("The B-52's" against "B52s").
    """
    kept = "".join(character for character in (artist or "").casefold() if character.isalnum() or character.isspace())
    words = " ".join(kept.split())
    article = "the "
    return words[len(article) :].strip() if words.startswith(article) else words


def _same_song_title(title: str | None) -> str:
    """A title with bracketed text and every non-alphanumeric character removed.

    Spaces go too: only that makes "Funky Town" a prefix of "Funky Town Vm
    Short Edit" once the version text is glued on.
    """
    kept = _TITLE_BRACKETS.sub(" ", (title or "").casefold())
    return "".join(character for character in kept if character.isalnum())


def _same_song_key(track: TrackRecord) -> tuple[str, str] | None:
    """The same-song identity of *track*, or ``None`` when a field is blank.

    A blank artist or title names nothing (a fully bracketed "(Intro)" title
    normalizes to an empty string), and two such rows must never be treated as
    one song.
    """
    artist = _same_song_artist(track.artist)
    title = _same_song_title(track.title)
    if not artist or not title:
        return None
    return artist, title


def _is_same_song(candidate: TrackRecord, listed: list[tuple[str, str]]) -> bool:
    """Whether *candidate* is a version of a song already among *listed* keys.

    A version shares the act and one title opens the other -- «Funkytown» and
    «Funky Town Vm Short Edit» -- so the shorter title must be a prefix of the
    longer one. It has to carry at least six characters: a bare "Love" says
    nothing about "Love Shack".
    """
    key = _same_song_key(candidate)
    if key is None:
        return False
    artist, title = key
    for listed_artist, listed_title in listed:
        if listed_artist != artist:
            continue
        shorter, longer = (title, listed_title) if len(title) <= len(listed_title) else (listed_title, title)
        if len(shorter) >= _SAME_SONG_MIN_TITLE_PREFIX and longer.startswith(shorter):
            return True
    return False


def _beats_neighbours(candidate: TrackRecord, neighbours: tuple[TrackRecord | None, ...]) -> bool:
    """Hold a track to the same tempo gate the generation path enforces.

    Scoring alone cannot express this: the optimizer prices an unreachable BPM
    out with UNPLAYABLE_TRANSITION_PENALTY, so a candidate that is perfect
    harmonically could otherwise win a slot at a tempo nobody can beatmatch.
    """
    for neighbour in neighbours:
        if neighbour is None or neighbour.bpm is None or candidate.bpm is None:
            continue
        if bpm_gate_difference_percent(neighbour, candidate) > MAX_ADJACENT_BPM_DIFFERENCE_PERCENT:
            return False
    return True


def _slot_fit(
    candidate: TrackRecord,
    left: TrackRecord | None,
    right: TrackRecord | None,
    scoring_config: TransitionScoringConfig,
) -> float:
    """Sum a candidate's transition scores against the neighbours of one slot."""
    fit = 0.0
    if left is not None:
        fit += score_transition(left, candidate, weights=scoring_config.weights, config=scoring_config).total_score
    if right is not None:
        fit += score_transition(candidate, right, weights=scoring_config.weights, config=scoring_config).total_score
    return fit


def _manual_prefix_length(ordered: list[TrackRecord], controls: DJControls) -> int:
    """How many leading tracks the DJ ordered by hand, exactly as `review.reorder` reads it."""
    present = {track.path for track in ordered}
    return sum(1 for path in controls.manual_order_paths if path in present)


def _usable(
    candidates: list[TrackRecord],
    present: set[str],
    listed: RepeatIndex,
    same_song_keys: list[tuple[str, str]],
) -> list[TrackRecord]:
    """The candidates still open for a step: absent from the list and not a duplicate.

    The duplicate rule is the readiness check's own (``listed`` indexes the list
    with `quality.duplicate_tracks`, the rule `candidate_pool` dedupes by), so
    another version of a song already in the list never joins it, even under a
    different path or with a typo in the artist (T11).
    ``same_song_keys`` adds the extension's stricter reading of one song, which
    catches the versions the engine's whole-title key cannot pair up.
    """
    usable: list[TrackRecord] = []
    for candidate in candidates:
        if candidate.path in present:
            continue
        if listed.repeats(candidate):
            continue
        if _is_same_song(candidate, same_song_keys):
            continue
        usable.append(candidate)
    return usable


def _closest_in_bpm(
    candidates: list[TrackRecord],
    ordered: list[TrackRecord],
    limit: int,
) -> list[TrackRecord]:
    """Return at most *limit* candidates, those nearest in tempo to the listed tracks.

    Distance is taken to the nearest listed tempo and the candidates' own order
    breaks ties, so the shortlist is stable for a given library. A candidate
    without a tempo sorts last instead of being dropped here: the beatmatch gate,
    not this bound, decides whether it can be mixed in.
    """
    tempos = [track.bpm for track in ordered if track.bpm is not None]
    if len(candidates) <= limit or not tempos:
        return list(candidates)

    def distance(candidate: TrackRecord) -> float:
        if candidate.bpm is None:
            return math.inf
        return min(abs(candidate.bpm - tempo) for tempo in tempos)

    return sorted(candidates, key=distance)[:limit]


def _allowed_gaps(
    ordered: list[TrackRecord],
    preserved: set[str],
    manual_prefix_length: int,
) -> list[tuple[int, TrackRecord | None, TrackRecord | None]]:
    """Every gap a new track may fill, as ``(gap, left, right)``.

    A gap is the slot before index ``gap``; ``len(ordered)`` is the end of the
    list, where the right neighbour is ``None``. Nothing goes before a protected
    opening track, after a protected closing track or inside the manual prefix.
    """
    length = len(ordered)
    gaps: list[tuple[int, TrackRecord | None, TrackRecord | None]] = []
    for gap in range(length + 1):
        if gap == 0 and ordered and ordered[0].path in preserved:
            continue
        if gap == length and ordered and ordered[-1].path in preserved:
            continue
        if 0 < gap < manual_prefix_length:
            continue
        gaps.append((gap, ordered[gap - 1] if gap > 0 else None, ordered[gap] if gap < length else None))
    return gaps


def _transition_score(
    left: TrackRecord,
    right: TrackRecord,
    scoring_config: TransitionScoringConfig,
    cache: dict[tuple, TransitionScore],
) -> float:
    """Price one adjacency the way the rest of this edit prices it, memoized per call."""
    return score_transition(
        left,
        right,
        weights=scoring_config.weights,
        config=scoring_config,
        cache=cache,
    ).total_score


def _period_fit(
    candidates: list[TrackRecord],
    ordered: list[TrackRecord],
    index: int,
    scoring_config: TransitionScoringConfig,
    cache: dict[tuple, TransitionScore],
) -> TrackRecord | None:
    """The candidate whose weakest transition with a slot's two neighbours is the highest.

    The slot is ``index`` of *ordered* as it stands now, so a track that entered an
    earlier slot of the same run is the neighbour its own slot is priced against, and
    the neighbour after it is still the track the list holds there. Ties go to the
    candidate with the better sum and then to the pool's own order, so one library
    always answers the same. ``None`` when no candidate can be mixed in there.
    """
    left = ordered[index - 1] if index > 0 else None
    right = ordered[index + 1] if index + 1 < len(ordered) else None
    best: tuple[tuple[float, float], TrackRecord] | None = None
    for candidate in _closest_in_bpm(candidates, ordered, _EXTEND_BPM_NEIGHBOUR_LIMIT):
        if not _beats_neighbours(candidate, (left, right)):
            continue
        new: list[float] = []
        if left is not None:
            new.append(_transition_score(left, candidate, scoring_config, cache))
        if right is not None:
            new.append(_transition_score(candidate, right, scoring_config, cache))
        key = (min(new), sum(new)) if new else (0.0, 0.0)
        if best is None or key > best[0]:
            best = (key, candidate)
    return best[1] if best is not None else None


def _best_extension(
    candidates: list[TrackRecord],
    ordered: list[TrackRecord],
    preserved: set[str],
    manual_prefix_length: int,
    scoring_config: TransitionScoringConfig,
    cache: dict[tuple, TransitionScore],
) -> tuple[TrackRecord, int] | None:
    """Return the candidate and gap whose weakest new transition is the best.

    Every allowed pair is priced, not the best gap of the first candidate in the
    pool: a candidate can sum well into a gap while ruining the transition it
    sits on, and a pair that keeps both of its own transitions strong is the
    better edit. Ties go to the pair that moves the list's transition sum the
    most in its favour -- the new transitions minus the one it breaks. ``None``
    when no candidate fits any allowed gap.

    S2 gives weak stretches priority. An allowed interior pair is a repair when
    the transition it breaks scores below ``_REPAIR_SCORE_THRESHOLD`` and both
    of its new transitions reach it. When any repair exists the best repair wins
    -- highest weakest new transition, ties to the weakest broken transition --
    rather than the tail, whose single new transition otherwise nearly always
    wins the old key. With no repair the rule above applies unchanged.
    """
    gaps = _allowed_gaps(ordered, preserved, manual_prefix_length)
    broken = {
        gap: _transition_score(left, right, scoring_config, cache)
        for gap, left, right in gaps
        if left is not None and right is not None
    }
    best: tuple[tuple[float, float], TrackRecord, int] | None = None
    best_repair: tuple[tuple[float, float], TrackRecord, int] | None = None
    for candidate in _closest_in_bpm(candidates, ordered, _EXTEND_BPM_NEIGHBOUR_LIMIT):
        for gap, left, right in gaps:
            if not _beats_neighbours(candidate, (left, right)):
                continue
            new: list[float] = []
            if left is not None:
                new.append(_transition_score(left, candidate, scoring_config, cache))
            if right is not None:
                new.append(_transition_score(candidate, right, scoring_config, cache))
            # An empty list has one gap and no neighbour: the first track has no transition to price.
            key = (min(new), sum(new) - broken.get(gap, 0.0)) if new else (0.0, 0.0)
            if best is None or key > best[0]:
                best = (key, candidate, gap)
            # Only allowed interior gaps carry a broken transition, so this is
            # exactly a (candidate, interior gap) pair.
            is_repair = (
                bool(new)
                and gap in broken
                and broken[gap] < _REPAIR_SCORE_THRESHOLD
                and min(new) >= _REPAIR_SCORE_THRESHOLD
            )
            if is_repair:
                repair_key = (min(new), -broken[gap])
                if best_repair is None or repair_key > best_repair[0]:
                    best_repair = (repair_key, candidate, gap)
    if best_repair is not None:
        return best_repair[1], best_repair[2]
    if best is None:
        return None
    return best[1], best[2]


def recommend_playlist(
    tracks: list[TrackRecord],
    strategy_name: StrategyName | str,
    controls: DJControls | None = None,
    weights_override: ScoringWeights | None = None,
    strategy_registry: StrategyRegistry | None = None,
    spectral_cohesion: float = 0.0,
    target_count: int | None = None,
    target_duration_minutes: float | None = None,
    played_seconds_per_track: float | None = None,
    color_anchor_path: str | None = None,
    loudness_band: LoudnessBand = DEFAULT_LOUDNESS_BAND,
    arc_strategy: str | None = None,
    anchor_bpm_band: bool = True,
    time_budget_seconds: float | None = GENERATION_TIME_BUDGET_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> PlaylistRecommendation:
    """Recommend a playlist using a strategy profile and optional DJ controls.

    ``color_anchor_path`` is an already-bound colour-gate anchor identity, supplied
    by the candidate-planning seam so the anchor this call gates against is the
    same one the pool was built for. A supplied path that is not in the pool fails
    closed rather than silently re-resolving a different anchor.

    ``target_count`` caps how many tracks the DJ actually plays, which is a
    different question from how many candidates the optimizer gets to choose
    among. Passing a wider pool with a smaller target lets it select rather than
    merely permute: on a real library, a pool of 50 trimmed to 10 scored 0.9002
    against 0.8716 for a pool of 10. ``None`` leaves the result untrimmed, but
    the optimizer is still handed a bounded shortlist -- sequencing every
    candidate costs far more than it returns.

    ``target_duration_minutes`` expresses the same cap the way a booked DJ
    actually knows it -- a slot length -- and wins over ``target_count`` when
    both are given. A fixed count cannot hit a slot: 10 tracks ran anywhere from
    36 to 71 minutes on a real library.

    ``played_seconds_per_track`` is how long each track is actually on air before
    the mix moves on. A DJ plays a segment, not the whole record, so summing full
    durations answers "how long is this music" rather than "how long is my set".
    ``None`` counts each track in full.

    ``arc_strategy`` decouples the energy SHAPE from the ordering strategy: the
    strategy still decides weights, filters and how the set is ordered, while
    ``arc_strategy`` names the curve the optimizer traces underneath it -- a
    warm-up shape over `harmonic_journey` ordering, for example. ``None`` keeps
    the legacy coupling where the strategy's own curve applies. It is trusted as
    an explicit request, so a curve that `traces_an_arc` would not pick on its
    own (``chill`` holds a level rather than climbing) still applies when asked
    for by name.

    ``anchor_bpm_band`` is a guard, not a default. The list is generated
    unbanded first and returned unchanged unless readiness would flag its
    «Rango de BPM». Only then, for a sized set with an opening, is it generated
    again with the pool held inside the 15 % band around that opening
    (`bpm_band.anchored_band`). The banded list replaces the unbanded one only
    when it is not shorter -- same or more tracks, same or more known minutes
    and no more untimed tracks, whether the set is sized in tracks or minutes
    -- and it really narrows the spread. With no opening, or no size, nothing
    changes.

    Each of those passes is guarded the same way against the key-clash charge
    (`_charge_guarded_pass`): when the charged search comes up short of the
    requested count or slot, the uncharged search runs and the fuller list wins.
    A list that fills its slot may hold a slightly different number of tracks
    or minutes above the slot than the uncharged search would have.

    ``time_budget_seconds`` is one allowance for the extra passes of the call,
    read from ``clock`` (monotonic) once. The first pass and its uncharged
    fallback always run, so the charge never shortens a list; the banded pass
    and its uncharged fallback start only before the deadline. Once it has
    passed, the unbanded list (or the banded one, when it ran and the keep rules
    prefer it) is returned with ``GENERATION_TIME_BUDGET_WARNING``. ``None``
    runs every pass.
    """
    allowance = _PassAllowance(clock, time_budget_seconds)
    result = _guarded_passes(
        allowance,
        tracks,
        strategy_name,
        controls,
        weights_override,
        strategy_registry,
        spectral_cohesion,
        target_count,
        target_duration_minutes,
        played_seconds_per_track,
        color_anchor_path,
        loudness_band,
        arc_strategy,
        anchor_bpm_band=anchor_bpm_band,
    )
    if not allowance.exhausted:
        return result
    return result.model_copy(update={"warnings": [*result.warnings, GENERATION_TIME_BUDGET_WARNING]})


class _PassAllowance:
    """One monotonic deadline shared by every extra pass of a `recommend_playlist` call."""

    def __init__(self, clock: Callable[[], float], seconds: float | None) -> None:
        self._clock = clock
        self._deadline = None if seconds is None else clock() + seconds
        self.exhausted = False

    def allows_another_pass(self) -> bool:
        """Whether an extra pass may start; a refusal is remembered for the warning."""
        if self._deadline is not None and self._clock() >= self._deadline:
            self.exhausted = True
        return not self.exhausted


def _guarded_passes(
    allowance: _PassAllowance,
    tracks: list[TrackRecord],
    strategy_name: StrategyName | str,
    controls: DJControls | None,
    weights_override: ScoringWeights | None,
    strategy_registry: StrategyRegistry | None,
    spectral_cohesion: float,
    target_count: int | None,
    target_duration_minutes: float | None,
    played_seconds_per_track: float | None,
    color_anchor_path: str | None,
    loudness_band: LoudnessBand,
    arc_strategy: str | None,
    *,
    anchor_bpm_band: bool,
) -> PlaylistRecommendation:
    """The unbanded pass, then the banded one when readiness would flag it (`recommend_playlist`)."""
    # The first pass's uncharged fallback is exempt from the allowance: it is what
    # keeps the 2.51.0 guarantee that the key-clash charge never shortens a list.
    unbanded, band_applies = _charge_guarded_pass(
        None,
        tracks,
        strategy_name,
        controls,
        weights_override,
        strategy_registry,
        spectral_cohesion,
        target_count,
        target_duration_minutes,
        played_seconds_per_track,
        color_anchor_path,
        loudness_band,
        arc_strategy,
        banded=False,
    )
    if not (anchor_bpm_band and band_applies and exceeds_set_drift(set_drift(unbanded.ordered_tracks))):
        return unbanded
    if not allowance.allows_another_pass():
        return unbanded
    banded, _ = _charge_guarded_pass(
        allowance,
        tracks,
        strategy_name,
        controls,
        weights_override,
        strategy_registry,
        spectral_cohesion,
        target_count,
        target_duration_minutes,
        played_seconds_per_track,
        color_anchor_path,
        loudness_band,
        arc_strategy,
        banded=True,
    )
    if _band_is_worth_it(banded.ordered_tracks, unbanded.ordered_tracks, played_seconds_per_track):
        return banded
    return unbanded


def _charge_guarded_pass(
    allowance: _PassAllowance | None,
    tracks: list[TrackRecord],
    strategy_name: StrategyName | str,
    controls: DJControls | None,
    weights_override: ScoringWeights | None,
    strategy_registry: StrategyRegistry | None,
    spectral_cohesion: float,
    target_count: int | None,
    target_duration_minutes: float | None,
    played_seconds_per_track: float | None,
    color_anchor_path: str | None,
    loudness_band: LoudnessBand,
    arc_strategy: str | None,
    *,
    banded: bool,
) -> tuple[PlaylistRecommendation, bool]:
    """One generation pass whose key-clash charge cannot leave the DJ short of the slot.

    The charged search runs first and is kept as it is unless it came up short
    of the requested count or slot (`_came_up_short`). Only then does the
    uncharged search run, and it wins when the charged list has fewer tracks or
    fewer known minutes, so the fuller list is returned. A charged list that
    fills its slot is kept without comparison: it may hold a slightly different
    number of tracks or minutes above the slot than the uncharged one. The charge is
    large enough to steer a beam search away from the only paths that finish: a
    real Rock 80s chill-arc list of 20 came back as its opening alone.

    With an ``allowance`` the uncharged search is an extra pass that waits on it,
    and without time left the charged list is all there is. ``None`` exempts it:
    the first pass of a call always gets its fallback.
    """
    arguments = (
        tracks,
        strategy_name,
        controls,
        weights_override,
        strategy_registry,
        spectral_cohesion,
        target_count,
        target_duration_minutes,
        played_seconds_per_track,
        color_anchor_path,
        loudness_band,
        arc_strategy,
    )
    charged, band_applies, charge_applied = _recommend_playlist_pass(*arguments, banded=banded)
    if not charge_applied or not _came_up_short(
        charged, target_count, target_duration_minutes, played_seconds_per_track
    ):
        return charged, band_applies
    if allowance is not None and not allowance.allows_another_pass():
        return charged, band_applies
    uncharged, _, _ = _recommend_playlist_pass(*arguments, banded=banded, key_clash_charge=False)
    if len(charged.ordered_tracks) < len(uncharged.ordered_tracks) or _played_duration(
        charged.ordered_tracks, played_seconds_per_track
    ) < _played_duration(uncharged.ordered_tracks, played_seconds_per_track):
        return uncharged, band_applies
    return charged, band_applies


_SHORT_WARNING_PREFIXES = ("Track count shortfall", "Duration shortfall")
_BEAM_EXHAUSTED_WARNING = "beam search budget exhausted"


def _came_up_short(
    result: PlaylistRecommendation,
    target_count: int | None,
    target_duration_minutes: float | None,
    played_seconds_per_track: float | None,
) -> bool:
    """Whether a list fell below its size, said so, or ran its beam search out of budget."""
    if any(
        warning.startswith(_SHORT_WARNING_PREFIXES) or _BEAM_EXHAUSTED_WARNING in warning for warning in result.warnings
    ):
        return True
    if target_duration_minutes is not None:
        return _played_duration(result.ordered_tracks, played_seconds_per_track) < target_duration_minutes * 60
    return target_count is not None and len(result.ordered_tracks) < target_count


def _band_is_worth_it(
    banded: list[TrackRecord],
    unbanded: list[TrackRecord],
    played_seconds_per_track: float | None,
) -> bool:
    """Whether the banded list is no shorter than the unbanded one and narrows its BPM spread.

    The rule holds for every sizing: a list sized in tracks still loses to a
    narrower one that plays fewer minutes. An untimed track counts as zero
    seconds and as one more untimed track, so it can only make the banded list
    read shorter, never fine.
    """
    if len(banded) < len(unbanded):
        return False
    if _untimed_count(banded) > _untimed_count(unbanded):
        return False
    if _played_duration(banded, played_seconds_per_track) < _played_duration(unbanded, played_seconds_per_track):
        return False
    return set_drift(banded) < set_drift(unbanded)


def _untimed_count(tracks: list[TrackRecord]) -> int:
    return sum(not track.duration for track in tracks)


def _recommend_playlist_pass(
    tracks: list[TrackRecord],
    strategy_name: StrategyName | str,
    controls: DJControls | None,
    weights_override: ScoringWeights | None,
    strategy_registry: StrategyRegistry | None,
    spectral_cohesion: float,
    target_count: int | None,
    target_duration_minutes: float | None,
    played_seconds_per_track: float | None,
    color_anchor_path: str | None,
    loudness_band: LoudnessBand,
    arc_strategy: str | None,
    *,
    banded: bool,
    key_clash_charge: bool = True,
) -> tuple[PlaylistRecommendation, bool, bool]:
    """One generation pass of `recommend_playlist`, with or without the anchored BPM band.

    The first flag says whether the band could apply at all: a sized set with an
    opening. The second says whether the optimizer searched with the key-clash
    charge, which only an arc traced by the optimizer does.
    """
    strategy = (strategy_registry or default_strategy_registry()).get(str(strategy_name))
    controls = controls or DJControls()
    # Decoupled slot role (T4): an explicit ``arc_strategy`` names the shape, and
    # the legacy path falls back to the ordering strategy's own curve when -- and
    # only when -- that curve actually traces an arc. ``arc_shape`` is then the
    # single switch every arc gate below reads; ``None`` restores today's behavior
    # exactly, so a strategy-order strategy keeps its sort when nothing is asked.
    arc_shape: str | None = arc_strategy
    if arc_shape is None and traces_an_arc(strategy.name):
        arc_shape = strategy.name
    # Session-scoped transition score cache: created fresh per call, threaded into
    # the optimizer and final scoring so repeated (left, right, weights) pairs are
    # computed once. Never persists between recommend_playlist calls.
    _score_cache: dict[tuple, TransitionScore] = {}
    warnings: list[str] = []
    scoring_config = transition_scoring_config(
        weights_override or strategy.weights, spectral_cohesion=spectral_cohesion
    )
    complete_tracks = [
        track for track in tracks if track.metadata_status == "complete" and track.path not in controls.excluded_paths
    ]
    incomplete_count = sum(track.metadata_status != "complete" for track in tracks)
    if incomplete_count:
        warnings.append(f"Excluded {incomplete_count} incomplete track(s)")

    filtered_tracks, filter_warnings = _apply_strategy_filters(
        complete_tracks, strategy, preserve_paths=preserved_control_paths(controls), loudness_band=loudness_band
    )
    warnings.extend(filter_warnings)
    # The DJ's explicit choice comes first; `same_genre` still infers one from
    # the anchor when nothing was asked for.
    active_genre = (
        normalize_requested_genre(controls.genre)
        if any(matches_requested_genre(track, controls.genre) for track in filtered_tracks)
        else None
    )
    filtered_tracks, requested_genre_warnings = _apply_requested_genre(
        filtered_tracks, controls.genre if controls is not None else None, preserved_control_paths(controls)
    )
    warnings.extend(requested_genre_warnings)
    if strategy.name == "same_genre" and not (controls is not None and controls.genre):
        anchor_genre = _resolve_anchor_genre(filtered_tracks, controls)
        filtered_tracks, genre_warnings = _apply_genre_filter(
            filtered_tracks, controls, preserve_paths=preserved_control_paths(controls)
        )
        warnings.extend(genre_warnings)
        if any(
            track.path not in preserved_control_paths(controls) and _normalized_genre(track) == anchor_genre
            for track in filtered_tracks
        ):
            active_genre = anchor_genre
    bound_anchor = None
    if strategy.name in COLOR_FILTER_STRATEGIES:
        gate = _COLOR_GATES[strategy.name]
        preserve_paths = preserved_control_paths(controls)
        before_generated = len([track for track in filtered_tracks if track.path not in preserve_paths])
        supplied_anchor = _bind_supplied_anchor(filtered_tracks, color_anchor_path)
        # A supplied path that cannot be bound fails closed: never re-resolve a
        # different track. Only re-resolve internally when no path was supplied.
        resolve_when_unbound = color_anchor_path is None
        filtered_tracks, bound_anchor = _apply_color_filter(
            filtered_tracks,
            controls,
            preserve_paths,
            gate=gate,
            anchor=supplied_anchor,
            resolve_when_unbound=resolve_when_unbound,
        )
        eligible_generated = [track for track in filtered_tracks if track.path not in preserve_paths]
        requested_total = _expected_set_length(
            filtered_tracks, target_duration_minutes, played_seconds_per_track, target_count
        )
        present_controls = len([track for track in filtered_tracks if track.path in preserve_paths])
        warnings.extend(
            _color_filter_warnings(
                gate=gate,
                bound_anchor=bound_anchor,
                eligible_generated_count=len(eligible_generated),
                generated_before_filter=before_generated,
                requested_total=requested_total,
                present_controls=present_controls,
            )
        )
    applied = apply_controls(filtered_tracks, controls)

    anchor_energy = _resolve_anchor_energy(applied)
    replacement_policy = ReplacementPolicy(
        energy_anchor=anchor_energy,
        genre=active_genre,
        color_anchor_path=bound_anchor.path if bound_anchor is not None else None,
        color_anchor_energy=bound_anchor.energy_level if bound_anchor is not None else None,
        color_anchor_profile=bound_anchor.spectral_profile if bound_anchor is not None else None,
        loudness_band=loudness_band,
    )
    if strategy.energy_tolerance is not None and anchor_energy is not None:
        preserve_paths = preserved_control_paths(controls)
        tolerance_filtered, tolerance_warnings = _apply_energy_tolerance(
            applied.candidate_tracks, strategy, anchor_energy, preserve_paths
        )
        warnings.extend(tolerance_warnings)
        applied = AppliedControls(
            candidate_tracks=tolerance_filtered,
            manual_prefix=applied.manual_prefix,
            locked_paths=applied.locked_paths,
            excluded_paths=applied.excluded_paths,
            start_path=applied.start_path,
            end_path=applied.end_path,
            genre=applied.genre,
        )

    manual_prefix = _manual_prefix_without_terminal_end(applied.manual_prefix, applied.end_path)
    if arc_shape is not None and any(
        left.bpm is not None
        and right.bpm is not None
        and bpm_gate_difference_percent(left, right) > MAX_ADJACENT_BPM_DIFFERENCE_PERCENT
        for left, right in zip(manual_prefix, manual_prefix[1:], strict=False)
    ):
        return (
            PlaylistRecommendation(
                ordered_tracks=[],
                transition_scores=[],
                strategy=strategy,
                warnings=[*warnings, "Mandatory manual prefix exceeds the BPM ceiling; revise the manual order"],
                applied_controls=applied.summary(),
                optimizer="constraint-validation",
                total_score=0.0,
                replacement_policy=replacement_policy,
            ),
            False,
            False,
        )
    manual_paths = {track.path for track in manual_prefix}
    remaining_tracks = [track for track in applied.candidate_tracks if track.path not in manual_paths]
    band_anchor = _band_anchor(manual_prefix, applied)
    band_applies = band_anchor is not None and (target_count is not None or target_duration_minutes is not None)

    def within_band(pool: list[TrackRecord]) -> list[TrackRecord]:
        # Applied after each branch's own BPM gate, so that gate still counts and
        # reports the tracks it drops as unplayable.
        if not banded or band_anchor is None or not band_applies:
            return pool
        return anchored_band(pool, float(band_anchor.bpm or 0.0), keep_paths=preserved_control_paths(controls))

    start_path = applied.start_path if not manual_prefix else None
    if manual_prefix and applied.start_path not in (None, manual_prefix[0].path):
        warnings.append("start_path ignored because manual order prefix is applied")

    if _vibe_metadata_unavailable(strategy, applied.candidate_tracks):
        warnings.append("same_vibe metadata unavailable; falling back to harmonic sequencing")

    if _uses_strategy_order(strategy) and arc_shape is None:
        # Strategy-order strategies have a single sequencing stage (no separate optimizer
        # pass), so `sequenced_tracks` here already IS the final order — one gate call,
        # seeded with the manual anchor when present, validates the whole thing at once.
        sequenced_tracks = _apply_terminal_constraints(within_band(remaining_tracks), start_path, applied.end_path)
        if manual_prefix:
            sequenced_tracks, dropped_bpm_jump_count = _drop_generated_tracks_after_impossible_bpm_jumps(
                [manual_prefix[-1], *sequenced_tracks]
            )
            sequenced_tracks = sequenced_tracks[1:]
        else:
            sequenced_tracks, dropped_bpm_jump_count = _drop_generated_tracks_after_impossible_bpm_jumps(
                sequenced_tracks
            )
        if dropped_bpm_jump_count:
            warnings.append(_bpm_jump_warning(dropped_bpm_jump_count))
        optimizer = "strategy-order"
        charge_applied = False
    else:
        # The optimizer branch has two distinct sequencing stages, so it needs two gate
        # calls: this first one filters the unordered candidate pool BEFORE `recommend_sequence`
        # picks the final adjacency (it never sees manual_prefix — there is no "final order" yet).
        # Shield the control tracks: this gate runs on an unordered pool, so the
        # anchor is not necessarily first, and recommend_sequence below rejects
        # the request outright if start_path is missing from what it receives.
        remaining_tracks, dropped_bpm_jump_count = _bpm_reachable_from(
            remaining_tracks, start_path, preserve_paths=preserved_control_paths(controls)
        )
        remaining_tracks = within_band(remaining_tracks)
        expected_set_length = _expected_set_length(
            remaining_tracks, target_duration_minutes, played_seconds_per_track, target_count
        )
        arc_subset_set_length = (
            _expected_arc_subset_length(
                remaining_tracks,
                target_duration_minutes,
                played_seconds_per_track,
                target_count,
            )
            if arc_shape is not None
            else expected_set_length
        )
        use_arc_subset = arc_shape is not None and arc_subset_set_length is not None
        if not use_arc_subset:
            remaining_tracks = _shortlist_for_sequencing(
                remaining_tracks,
                expected_set_length,
                preserve_paths=preserved_control_paths(controls),
            )
        if dropped_bpm_jump_count:
            warnings.append(_bpm_jump_warning(dropped_bpm_jump_count))
        generated_target_length = (
            min(len(remaining_tracks), max(0, arc_subset_set_length - len(manual_prefix)))
            if use_arc_subset and arc_subset_set_length is not None
            else None
        )
        if use_arc_subset and arc_subset_set_length is not None and arc_subset_set_length < len(manual_prefix):
            warnings.append(
                f"Arc target of {arc_subset_set_length} track(s) is shorter than the "
                f"{len(manual_prefix)} manually ordered track(s); no generated tracks were added"
            )
        generated_mandatory_paths = preserved_control_paths(controls) - manual_paths
        while True:
            sequenced = recommend_sequence(
                remaining_tracks,
                start_path=start_path,
                end_path=applied.end_path,
                weights=scoring_config.weights,
                cache=_score_cache,
                config=scoring_config,
                arc_strategy=arc_shape,
                # A tempo jump the DJ cannot beatmatch is not a bad option, it is not
                # an option -- the sequencer routes around it instead of pricing it.
                max_bpm_difference_percent=MAX_ADJACENT_BPM_DIFFERENCE_PERCENT,
                # The shape must span the set the DJ plays, not the pool it is drawn
                # from. Sizing it by the pool showed only the opening fraction of the
                # curve, so a warm-up never climbed and a journey's peak sat past the
                # end of the set.
                arc_length=(
                    generated_target_length + len(manual_prefix)
                    if generated_target_length is not None
                    else arc_subset_set_length
                ),
                target_length=generated_target_length,
                mandatory_paths=generated_mandatory_paths,
                external_start=manual_prefix[-1] if manual_prefix else None,
                arc_slot_offset=len(manual_prefix),
                key_clash_charge=key_clash_charge,
            )
            selected = [*manual_prefix, *sequenced.ordered_tracks]
            if (
                target_duration_minutes is None
                or generated_target_length is None
                or not sequenced.ordered_tracks
                or any(track.duration is None for track in selected)
                or generated_target_length >= len(remaining_tracks)
                or _played_duration(selected, played_seconds_per_track) >= target_duration_minutes * 60
            ):
                break
            generated_target_length += 1
        sequenced_tracks = sequenced.ordered_tracks
        optimizer = sequenced.optimizer
        # The optimizer only charges a clash while it traces an arc.
        charge_applied = key_clash_charge and arc_shape is not None
        warnings.extend(sequenced.warnings)
        # The sequencer orders everything it is handed, so a track with no
        # playable neighbour still comes back -- parked at an edge, where the
        # penalty is cheapest. Cut those loose now that the true order is known.
        sequenced_tracks, unplayable_count = _drop_generated_tracks_after_impossible_bpm_jumps(
            sequenced_tracks, preserve_paths=preserved_control_paths(controls)
        )
        # Report THIS gate's drop, not the branch's running total. The reachability
        # gate above already warned for its own tracks, and both warnings carry the
        # same text, so a cumulative count here reads as a second drop of that size.
        if unplayable_count:
            warnings.append(_bpm_jump_warning(unplayable_count))
        # Second gate call: now that the true final order is known, re-validate it seeded
        # with the manual anchor. This can drop more than just the manual->generated seam
        # (it walks the whole chain, same as the pre-existing start_path/anchor pattern), so
        # the warning describes the mechanism ("re-validating... anchored on") rather than
        # claiming the manual track specifically caused every drop.
        if manual_prefix:
            seeded, post_sequencing_dropped_count = _drop_generated_tracks_after_impossible_bpm_jumps(
                [manual_prefix[-1], *sequenced_tracks]
            )
            sequenced_tracks = seeded[1:]
            if post_sequencing_dropped_count:
                warnings.append(
                    _bpm_jump_warning(
                        post_sequencing_dropped_count,
                        suffix=" while re-validating the sequence anchored on the manually ordered tracks",
                    )
                )

    ordered_tracks = [*manual_prefix, *sequenced_tracks]
    preserve_paths = preserved_control_paths(controls)
    if target_duration_minutes is not None:
        desired = len(
            _trim_to_duration(
                ordered_tracks, target_duration_minutes, played_seconds_per_track=played_seconds_per_track
            )
        )
        desired = max(desired, len(preserve_paths))
        full_order = ordered_tracks
        while True:
            ordered_tracks, trim_warnings = _trim_preserving_controls(full_order, desired, preserve_paths)
            if (
                not ordered_tracks
                or desired >= len(full_order)
                or _played_duration(ordered_tracks, played_seconds_per_track) >= target_duration_minutes * 60
            ):
                warnings.extend(trim_warnings)
                break
            desired += 1
        if any(track.duration is None for track in ordered_tracks):
            warnings.append("Duration is unknown for one or more tracks; slot coverage cannot be verified")
        elif _played_duration(ordered_tracks, played_seconds_per_track) < target_duration_minutes * 60:
            warnings.append("Duration shortfall: the selected playable tracks do not cover the requested slot")
    elif target_count is not None:
        ordered_tracks, trim_warnings = _trim_preserving_controls(ordered_tracks, target_count, preserve_paths)
        warnings.extend(trim_warnings)
        if len(ordered_tracks) < target_count:
            warnings.append(f"Track count shortfall: selected {len(ordered_tracks)} of {target_count} requested tracks")

    # "Genre locked to 'Classical'" is true and useless on its own when the DJ
    # asked for thirty minutes and got four. Some genres are simply too small a
    # corner of the library to fill a slot, and that is worth saying out loud.
    requested_genre = controls.genre if controls is not None else None
    expected = _expected_set_length(ordered_tracks, target_duration_minutes, played_seconds_per_track, target_count)
    if requested_genre and expected is not None and len(ordered_tracks) < expected:
        warnings.append(
            f"Genre '{requested_genre.strip()}' left the set short: "
            f"{len(ordered_tracks)} track(s) for a slot that wants about {expected}"
        )
    transition_scores = _score_ordered_tracks(ordered_tracks, scoring_config, cache=_score_cache)
    warnings.extend(_spectral_jump_warnings(ordered_tracks))

    return (
        PlaylistRecommendation(
            ordered_tracks=ordered_tracks,
            transition_scores=transition_scores,
            strategy=strategy,
            warnings=warnings,
            applied_controls=applied.summary(),
            optimizer=optimizer,
            total_score=sum(score.total_score for score in transition_scores),
            replacement_policy=replacement_policy,
        ),
        band_applies,
        charge_applied,
    )


def _band_anchor(manual_prefix: list[TrackRecord], applied: AppliedControls) -> TrackRecord | None:
    """The opening the BPM band is measured from: the first manual track, else the start track."""
    if manual_prefix:
        opening: TrackRecord | None = manual_prefix[0]
    else:
        opening = next((track for track in applied.candidate_tracks if track.path == applied.start_path), None)
    if opening is None or not is_valid_bpm(opening.bpm):
        return None
    return opening


def _played_duration(tracks: list[TrackRecord], segment: float | None) -> float:
    return sum(min(track.duration or 0.0, segment) if segment else (track.duration or 0.0) for track in tracks)


def _trim_preserving_controls(
    tracks: list[TrackRecord], count: int, mandatory: set[str]
) -> tuple[list[TrackRecord], list[str]]:
    """Choose an ordered, BPM-valid subsequence without discarding DJ controls."""
    paths = {track.path for track in tracks}
    if mandatory - paths:
        return [], ["Mandatory control tracks are missing after playlist gates; no complete controlled set returned"]
    if len(mandatory) > count:
        return [], ["Mandatory controls exceed the requested track count; no tracks were silently discarded"]
    if len(tracks) <= count or mandatory <= {track.path for track in tracks[:count]}:
        return tracks[:count], []
    required = {index for index, track in enumerate(tracks) if track.path in mandatory}

    @cache
    def choose(previous: int, slots: int) -> tuple[int, ...] | None:
        pending = [index for index in required if index > previous]
        if slots == 0:
            return () if not pending else None
        if len(pending) > slots or len(tracks) - previous - 1 < slots:
            return None
        stop = min(pending) + 1 if pending else len(tracks)
        for index in range(previous + 1, stop):
            if previous >= 0:
                left, right = tracks[previous], tracks[index]
                if (
                    left.bpm is not None
                    and right.bpm is not None
                    and bpm_gate_difference_percent(left, right) > MAX_ADJACENT_BPM_DIFFERENCE_PERCENT
                ):
                    continue
            tail = choose(index, slots - 1)
            if tail is not None:
                return (index, *tail)
        return None

    selected = choose(-1, count)
    if selected is None:
        return [], [
            "No BPM-valid ordered selection fits the requested count and mandatory controls; "
            "revise the count or controls"
        ]
    return [tracks[index] for index in selected], []


def recommendation_limited(
    recommendation: PlaylistRecommendation, count: int, *, spectral_cohesion: float
) -> PlaylistRecommendation:
    """Cap a prepared set while preserving its recorded mandatory controls.

    The capped set is scored with the same spectral cohesion the optimizer
    ordered it with (T2/S4): scoring it at 0.0 stored inflated scores that the
    first review edit then "lost" on transitions it never touched.
    """
    controls = DJControls.model_validate(recommendation.applied_controls)
    ordered, warnings = _trim_preserving_controls(
        recommendation.ordered_tracks, count, preserved_control_paths(controls)
    )
    rescored = _rescored(recommendation, ordered, spectral_cohesion)
    return rescored.model_copy(update={"warnings": [*recommendation.warnings, *warnings]})


def _trim_to_duration(
    tracks: list[TrackRecord],
    target_minutes: float,
    *,
    played_seconds_per_track: float | None = None,
) -> list[TrackRecord]:
    """Keep tracks from the front until the set covers the booked slot.

    A booked DJ knows their slot in minutes, not in track count. A fixed count of
    10 produced sets between 36 and 71 minutes on a real library, because track
    lengths vary by nearly a factor of two.

    ``played_seconds_per_track`` is how long each track is on air before the mix
    moves on, since a DJ plays a segment rather than the whole record. A track
    shorter than that segment only contributes its own length -- you cannot play
    two minutes of a ninety-second edit. ``None`` counts each track in full.

    The last track is included when it starts before the slot ends, so the set
    covers the slot rather than falling short of it.
    """
    target_seconds = target_minutes * 60
    kept: list[TrackRecord] = []
    elapsed = 0.0
    for candidate in tracks:
        if elapsed >= target_seconds:
            break
        kept.append(candidate)
        length = candidate.duration or 0.0
        elapsed += min(length, played_seconds_per_track) if played_seconds_per_track else length
    return kept


def _manual_prefix_without_terminal_end(manual_prefix: list[TrackRecord], end_path: str | None) -> list[TrackRecord]:
    if end_path is None:
        return manual_prefix
    return [track for track in manual_prefix if track.path != end_path]


def _shortlist_for_sequencing(
    tracks: list[TrackRecord],
    set_length: int | None,
    *,
    preserve_paths: set[str] | None = None,
) -> list[TrackRecord]:
    """Cap what the optimizer sequences at a few candidates per slot it will fill.

    The pool arrives interleaved by energy, so taking the front of it keeps the
    spread a shape needs while cutting the sequencing cost, which climbs far
    faster than the quality it buys. Control tracks are kept whatever the cap.

    A caller that names no set length still gets a cap. `prep_copilot` is one:
    it sequences three variants off the full pool, so leaving it uncapped cost
    three times the full sequencing bill for a plan the DJ skims.
    """
    limit = (
        _UNBOUNDED_SEQUENCING_CANDIDATES
        if set_length is None
        else max(_MIN_SEQUENCING_CANDIDATES, set_length * _SEQUENCING_CANDIDATES_PER_SLOT)
    )
    if len(tracks) <= limit:
        return tracks
    protected = preserve_paths or set()
    kept = [item for item in tracks if item.path in protected]
    for item in tracks:
        if len(kept) >= limit:
            break
        if item.path not in protected:
            kept.append(item)
    return kept


def _expected_set_length(
    candidates: list[TrackRecord],
    target_duration_minutes: float | None,
    played_seconds_per_track: float | None,
    target_count: int | None,
) -> int | None:
    """Return how many tracks the DJ will actually play, if the caller said.

    ``None`` when the caller asked for no cap, which leaves the shape spanning
    the whole sequence -- there is nothing to trim it down to.

    With no ``played_seconds_per_track`` each track counts its own length, so
    the estimate uses the candidates' mean duration. It only has to be close:
    it sizes a curve, and being a track or two out moves every target by a few
    percent.
    """
    if target_duration_minutes is None:
        return target_count
    seconds = played_seconds_per_track
    if seconds is None:
        durations = [track.duration for track in candidates if track.duration]
        seconds = sum(durations) / len(durations) if durations else None
    if not seconds:
        return target_count
    return max(1, math.ceil(target_duration_minutes * 60 / seconds))


def _expected_arc_subset_length(
    candidates: list[TrackRecord],
    target_duration_minutes: float | None,
    played_seconds_per_track: float | None,
    target_count: int | None,
) -> int | None:
    """Size only the arc subset for tracks shorter than the played segment."""
    expected = _expected_set_length(
        candidates,
        target_duration_minutes,
        played_seconds_per_track,
        target_count,
    )
    if target_duration_minutes is None or played_seconds_per_track is None:
        return expected
    effective = [min(track.duration, played_seconds_per_track) for track in candidates if track.duration]
    if not effective:
        return expected
    return max(1, math.ceil(target_duration_minutes * 60 / (sum(effective) / len(effective))))


def _uses_strategy_order(strategy: PlaylistStrategy) -> bool:
    if traces_an_arc(strategy.name):
        return False
    return strategy.sort_hint in {"energy_ascending", "energy_descending", "bpm_ascending"}


def _apply_terminal_constraints(
    tracks: list[TrackRecord], start_path: str | None, end_path: str | None
) -> list[TrackRecord]:
    ordered = list(tracks)
    if start_path is not None:
        ordered = _move_path_to_edge(ordered, start_path, first=True)
    if end_path is not None:
        ordered = _move_path_to_edge(ordered, end_path, first=False)
    return ordered


def _move_path_to_edge(tracks: list[TrackRecord], path: str, *, first: bool) -> list[TrackRecord]:
    matching = [track for track in tracks if track.path == path]
    if not matching:
        return tracks
    others = [track for track in tracks if track.path != path]
    return [*matching, *others] if first else [*others, *matching]


def normalize_requested_genre(requested: str | None) -> str | None:
    """Casefold and trim a DJ-requested genre; ``None`` when nothing was requested.

    Kept public because the Prep Copilot variant filter and the Build genre
    prefilter must agree on what "the requested genre" means.
    """
    wanted = (requested or "").strip().casefold()
    return wanted or None


def matches_requested_genre(track: TrackRecord, requested: str | None) -> bool:
    """ONE shared genre contract: casefolded whole-string equality.

    Both the Build genre prefilter (``_apply_requested_genre``) and the Prep
    Copilot variant filter (``_filter_tracks_for_variant``) call this, so a
    focus like "classical" matches a "Classical" track in every layer. A
    split-brain contract (casefolded prefilter, case-sensitive variant filter)
    once let a lowercase focus silently empty a variant pool down to its
    protected paths only.
    """
    wanted = normalize_requested_genre(requested)
    return wanted is not None and _normalized_genre(track) == wanted


def matches_requested_genre_tag(tags: list[str] | None, requested: str | None) -> bool:
    """Apply the same shared genre contract to tag bridges (balanced variant)."""
    wanted = normalize_requested_genre(requested)
    if wanted is None:
        return False
    return any((tag or "").strip().casefold() == wanted for tag in (tags or []))


def _apply_requested_genre(
    tracks: list[TrackRecord], requested: str | None, preserve_paths: set[str]
) -> tuple[list[TrackRecord], list[str]]:
    """Keep only the requested genre, or say why the request could not be met.

    Independent of the strategy on purpose: the shape of a set and the corner of
    the library it is drawn from are separate choices, and coupling them meant
    a genre-locked set had to give up its energy arc.

    An unmatchable genre falls back to the unfiltered pool rather than returning
    nothing -- some genres are simply too small to fill a slot, and a set the DJ
    can edit beats an empty screen.
    """
    if normalize_requested_genre(requested) is None:
        return tracks, []
    eligible = [track for track in tracks if matches_requested_genre(track, requested)]
    if not eligible:
        return tracks, [f"No candidates in genre '{requested.strip()}'; showing every genre instead"]
    kept = [track for track in tracks if track.path in preserve_paths or matches_requested_genre(track, requested)]
    return kept, [f"Genre locked to '{requested.strip()}'"]


def _apply_strategy_filters(
    tracks: list[TrackRecord],
    strategy: PlaylistStrategy,
    preserve_paths: set[str],
    loudness_band: LoudnessBand,
    *,
    sort_candidates: bool = True,
) -> tuple[list[TrackRecord], list[str]]:
    filtered = tracks
    warnings: list[str] = []
    if strategy.energy_range is not None:
        low, high = strategy.energy_range
        filtered = [
            track
            for track in filtered
            if track.path in preserve_paths or (track.energy_level is not None and low <= track.energy_level <= high)
        ]
        removed = len(tracks) - len(filtered)
        if removed:
            warnings.append(f"Filtered {removed} track(s) outside {strategy.name} energy range")
    if strategy.bpm_range is not None:
        low, high = strategy.bpm_range
        before = len(filtered)
        filtered = [
            track
            for track in filtered
            if track.path in preserve_paths or (track.bpm is not None and low <= track.bpm <= high)
        ]
        removed = before - len(filtered)
        if removed:
            warnings.append(f"Filtered {removed} track(s) outside {strategy.name} BPM range")
    if strategy.loudness_band:
        measured = {track.path: lufs for track in filtered if (lufs := _measured_lufs(track)) is not None}
        before = len(filtered)
        filtered = [
            track
            for track in filtered
            if track.path in preserve_paths
            or track.path not in measured
            or loudness_band.contains(measured[track.path])
        ]
        removed = before - len(filtered)
        if removed:
            warnings.append(f"Filtered {removed} track(s) outside loudness target band")
        left_in = before - len(measured)
        if left_in:
            warnings.append(f"Loudness coverage {len(measured)} of {before} applied; {left_in} left in")
    return (_sort_by_hint(filtered, strategy) if sort_candidates else filtered), warnings


def _measured_lufs(track: TrackRecord) -> float | None:
    profile = track.loudness_profile
    if profile is None or not is_complete_measurement(profile):
        return None
    return profile.lufs_integrated


def _apply_genre_filter(
    tracks: list[TrackRecord], controls: DJControls, preserve_paths: set[str]
) -> tuple[list[TrackRecord], list[str]]:
    anchor_genre = _resolve_anchor_genre(tracks, controls)
    if anchor_genre is None:
        return tracks, []

    warnings = [f"same_genre filter applied: {anchor_genre}"]
    filtered = [track for track in tracks if track.path in preserve_paths or _normalized_genre(track) == anchor_genre]
    eligible = [track for track in filtered if track.path not in preserve_paths]
    if not eligible:
        warnings.append(
            f"same_genre: no candidates match anchor genre '{anchor_genre}'; falling back to unfiltered scoring"
        )
        return tracks, warnings
    return filtered, warnings


def _resolve_anchor_genre(tracks: list[TrackRecord], controls: DJControls) -> str | None:
    by_path = {track.path: track for track in tracks}
    if (
        controls.start_path is not None
        and (start_track := by_path.get(controls.start_path)) is not None
        and (start_genre := _normalized_genre(start_track))
    ):
        return start_genre

    manual_genres = [
        genre
        for path in controls.manual_order_paths
        if path not in controls.excluded_paths and (track := by_path.get(path)) is not None
        if (genre := _normalized_genre(track)) is not None
    ]
    if manual_genres:
        return _dominant_genre(manual_genres)

    for track in tracks:
        if genre := _normalized_genre(track):
            return genre
    return None


def _dominant_genre(genres: list[str]) -> str:
    first_seen: dict[str, int] = {}
    counts: dict[str, int] = {}
    for index, genre in enumerate(genres):
        first_seen.setdefault(genre, index)
        counts[genre] = counts.get(genre, 0) + 1
    return min(counts, key=lambda genre: (-counts[genre], first_seen[genre]))


def prefilter_strategy_candidates(
    tracks: list[TrackRecord],
    strategy_name: StrategyName | str,
    controls: DJControls | None = None,
    strategy_registry: StrategyRegistry | None = None,
    loudness_band: LoudnessBand = DEFAULT_LOUDNESS_BAND,
) -> list[TrackRecord]:
    """Apply a strategy's hard filters to a full candidate pool before interactive capping.

    Interactive adapters truncate the candidate pool for optimizer speed; running
    the same hard filters ``recommend_playlist`` applies (energy/BPM ranges, anchor
    genre, anchor color, energy tolerance) BEFORE that truncation keeps the capped
    pool full of strategy-viable tracks instead of arbitrary scan-order ones.
    """
    strategy = (strategy_registry or default_strategy_registry()).get(str(strategy_name))
    controls = controls or DJControls()
    preserve_paths = preserved_control_paths(controls)
    complete_tracks = [
        track for track in tracks if track.metadata_status == "complete" and track.path not in controls.excluded_paths
    ]

    filtered, _ = _apply_strategy_filters(
        complete_tracks, strategy, preserve_paths=preserve_paths, loudness_band=loudness_band
    )
    # Before the interactive cap, or the 120 slots fill with genres the set will
    # then filter away, leaving a handful of candidates to sequence.
    filtered, _ = _apply_requested_genre(filtered, controls.genre, preserve_paths)
    if strategy.name == "same_genre" and not controls.genre:
        filtered, _ = _apply_genre_filter(filtered, controls, preserve_paths=preserve_paths)
    if strategy.name in COLOR_FILTER_STRATEGIES:
        # The prefilter stays warningless (warning ownership is recommend_playlist's);
        # it only narrows the pool to strict-eligible candidates before the cap.
        filtered, _ = _apply_color_filter(filtered, controls, preserve_paths, gate=_COLOR_GATES[strategy.name])
    if strategy.energy_tolerance is not None:
        # apply_controls re-validates control paths; a control track filtered out
        # upstream would raise here, so fall back to skipping the tolerance
        # prefilter and let recommend_playlist surface the real error.
        with contextlib.suppress(ValueError):
            applied = apply_controls(filtered, controls)
            anchor_energy = _resolve_anchor_energy(applied)
            if anchor_energy is not None:
                filtered, _ = _apply_energy_tolerance(applied.candidate_tracks, strategy, anchor_energy, preserve_paths)
    return filtered


def resolve_color_anchor_path(
    tracks: list[TrackRecord],
    strategy_name: StrategyName | str,
    controls: DJControls | None = None,
    loudness_band: LoudnessBand = DEFAULT_LOUDNESS_BAND,
) -> str | None:
    """Bind a colour-gate anchor path from the pre-anchor candidate pool.

    Runs the SAME pre-anchor stages `recommend_playlist` applies (completeness,
    shared strategy/range filters, requested genre) and returns the resolved
    anchor's path so callers can protect that identity through dedupe/cap before
    handing it back to `recommend_playlist`. Returns ``None`` when no anchor can
    be bound (the prerequisite-missing case).

    Both colour strategies need this: the gate runs once in the prefilter and again
    in `recommend_playlist`, and re-resolving from the reshaped pool can bind a
    different anchor than the pool was narrowed for — which empties a pool that had
    already passed.
    """
    strategy = default_strategy_registry().get(str(strategy_name))
    controls = controls or DJControls()
    preserve_paths = preserved_control_paths(controls)
    complete_tracks = [
        track for track in tracks if track.metadata_status == "complete" and track.path not in controls.excluded_paths
    ]
    filtered, _ = _apply_strategy_filters(
        complete_tracks, strategy, preserve_paths=preserve_paths, loudness_band=loudness_band
    )
    filtered, _ = _apply_requested_genre(filtered, controls.genre, preserve_paths)
    anchor = _resolve_color_anchor(filtered, controls)
    return anchor.path if anchor is not None else None


def _dominant_color_value(colors: list[ColorName]) -> ColorName:
    first_seen: dict[ColorName, int] = {}
    counts: dict[ColorName, int] = {}
    for index, color in enumerate(colors):
        first_seen.setdefault(color, index)
        counts[color] = counts.get(color, 0) + 1
    return min(counts, key=lambda color: (-counts[color], first_seen[color]))


def _is_finite_positive(value: float) -> bool:
    return math.isfinite(value) and value > 0.0


def _relative_delta(candidate: float, anchor: float) -> float | None:
    """Return ``abs(candidate - anchor) / anchor``, or ``None`` when it fails closed.

    A zero or non-finite denominator, or a non-finite numerator, has no honest
    relative meaning, so eligibility fails closed rather than admitting the
    candidate on a degenerate comparison.
    """
    if not _is_finite_positive(anchor) or not math.isfinite(candidate):
        return None
    return abs(candidate - anchor) / anchor


def _spectral_profile_close(anchor: SpectralProfile, candidate: SpectralProfile) -> bool:
    """Return whether a candidate sits inside the anchor-relative proximity gate.

    The gate requires finite RGB ratios with a positive sum on both profiles, plus
    finite positive centroid and rolloff on the anchor (the relative-delta
    denominators). Any degenerate value fails closed. Applied to every
    dominant-color label, not only MIXED.
    """
    anchor_rgb = (anchor.red_ratio, anchor.green_ratio, anchor.blue_ratio)
    candidate_rgb = (candidate.red_ratio, candidate.green_ratio, candidate.blue_ratio)
    if not all(math.isfinite(value) for value in (*anchor_rgb, *candidate_rgb)):
        return False
    if sum(anchor_rgb) <= 0.0 or sum(candidate_rgb) <= 0.0:
        return False
    l1 = sum(abs(a - b) for a, b in zip(anchor_rgb, candidate_rgb, strict=True))
    if l1 > COLOR_RGB_L1_MAX and not math.isclose(l1, COLOR_RGB_L1_MAX, rel_tol=0.0, abs_tol=1e-12):
        return False

    centroid_delta = _relative_delta(candidate.centroid_hz, anchor.centroid_hz)
    if centroid_delta is None or centroid_delta > COLOR_CENTROID_REL_MAX:
        return False
    rolloff_delta = _relative_delta(candidate.rolloff_hz, anchor.rolloff_hz)
    return rolloff_delta is not None and rolloff_delta <= COLOR_ROLLOFF_REL_MAX


def _color_eligible(anchor: TrackRecord, candidate: TrackRecord, *, match_energy: bool) -> bool:
    """Return whether *candidate* is a strict generated match for a colour gate.

    A generated candidate is eligible when it shares the anchor's dominant-color
    label AND passes the bounded anchor-relative RGB L1 / centroid / rolloff
    proximity gate. The gate applies to EVERY dominant-color label (RED, GREEN,
    BLUE and MIXED alike): label equality is necessary but NOT sufficient for any
    colour. Any missing prerequisite fails closed.

    ``match_energy`` adds the one predicate that separates `same_color_energy`
    from `same_color`: the candidate must share the anchor's EXACT energy level.
    With it off, energy stays a weighted scoring preference and never gates
    eligibility.
    """
    anchor_profile = anchor.spectral_profile
    candidate_profile = candidate.spectral_profile
    if anchor_profile is None or candidate_profile is None:
        return False
    if match_energy and (anchor.energy_level is None or candidate.energy_level != anchor.energy_level):
        return False
    if candidate_profile.dominant_color != anchor_profile.dominant_color:
        return False
    return _spectral_profile_close(anchor_profile, candidate_profile)


def _resolve_color_anchor(tracks: list[TrackRecord], controls: DJControls) -> TrackRecord | None:
    """Bind the single anchor TRACK for a bounded colour gate.

    The strict path binds a specific track rather than a bare colour, so
    anchor-relative eligibility (the bounded proximity gate) has a concrete
    profile to measure against. Precedence, unchanged from the colour resolver
    this replaced: the start-path track; else the first manual-prefix record
    carrying the majority manual color; else the first profiled record. Locked
    controls never select the anchor — they are preserved exceptions, not anchor
    candidates. Shared by `same_color` and `same_color_energy`: they bind the same
    anchor and differ only in what they then demand of a candidate.
    """
    by_path = {track.path: track for track in tracks}
    if (
        controls.start_path is not None
        and (start_track := by_path.get(controls.start_path)) is not None
        and start_track.spectral_profile is not None
    ):
        return start_track

    manual_profiled = [
        (manual_track, profile)
        for path in controls.manual_order_paths
        if path not in controls.excluded_paths and (manual_track := by_path.get(path)) is not None
        if (profile := manual_track.spectral_profile) is not None
    ]
    if manual_profiled:
        majority_color = _dominant_color_value([profile.dominant_color for _, profile in manual_profiled])
        for manual_track, profile in manual_profiled:
            if profile.dominant_color == majority_color:
                return manual_track

    # Locked paths are skipped here, not only in the branches above: the candidate
    # pool puts every control at the front, so an unfiltered scan would make a
    # locked track the anchor whenever no start/manual control named one.
    for candidate in tracks:
        if candidate.path not in controls.locked_paths and candidate.spectral_profile is not None:
            return candidate
    return None


def _bind_supplied_anchor(tracks: list[TrackRecord], anchor_path: str | None) -> TrackRecord | None:
    """Resolve a supplied bound anchor path to its track, or ``None`` if absent.

    A supplied path is an already-bound identity from the candidate context seam;
    it must map to the exact same track through dedupe/cap. When it is missing
    from the pool the caller fails closed rather than re-resolving a different
    track.
    """
    if anchor_path is None:
        return None
    return next((track for track in tracks if track.path == anchor_path), None)


def _anchor_meets_prerequisites(anchor: TrackRecord, gate: _ColorGate) -> bool:
    """Return whether *anchor* carries everything its gate needs to measure against."""
    if anchor.spectral_profile is None:
        return False
    return not (gate.match_energy and anchor.energy_level is None)


def _apply_color_filter(
    tracks: list[TrackRecord],
    controls: DJControls,
    preserve_paths: set[str],
    *,
    gate: _ColorGate,
    anchor: TrackRecord | None = None,
    resolve_when_unbound: bool = True,
) -> tuple[list[TrackRecord], TrackRecord | None]:
    """Filter to strict bounded-colour-gate eligibility, preserving controls.

    Controls (preserved paths) always survive, even when they fail strict
    generated-candidate eligibility. Non-control candidates survive only when
    `_color_eligible(anchor, candidate, match_energy=gate.match_energy)` holds. The
    pool NEVER widens to unfiltered scoring — both colour strategies fail closed.
    This helper is warningless by design; `recommend_playlist` owns the
    prerequisite / shortage / empty-pool warnings via `_color_filter_warnings`,
    because only it knows the requested count and the controls actually present.

    When ``resolve_when_unbound`` is ``False`` and no ``anchor`` is bound, the
    filter fails closed instead of re-resolving — this is the supplied-but-invalid
    bound-path case, where re-resolving a different track would violate the
    immutable-anchor contract.

    Returns the filtered tracks and the bound anchor (or ``None`` when no anchor
    could be resolved — the prerequisite-missing case).
    """
    if anchor is not None:
        bound_anchor: TrackRecord | None = anchor
    elif resolve_when_unbound:
        bound_anchor = _resolve_color_anchor(tracks, controls)
    else:
        bound_anchor = None
    if bound_anchor is None or not _anchor_meets_prerequisites(bound_anchor, gate):
        # Prerequisite missing: keep only preserved controls, drop every generated
        # candidate. Never widen to the unfiltered pool.
        return [track for track in tracks if track.path in preserve_paths], bound_anchor

    filtered = [
        track
        for track in tracks
        if track.path in preserve_paths or _color_eligible(bound_anchor, track, match_energy=gate.match_energy)
    ]
    return filtered, bound_anchor


def _color_filter_warnings(
    *,
    gate: _ColorGate,
    bound_anchor: TrackRecord | None,
    eligible_generated_count: int,
    generated_before_filter: int,
    requested_total: int | None,
    present_controls: int,
) -> list[str]:
    """Own a colour gate's prerequisite / empty-pool / shortage warnings.

    A strategy whose registered description claims a "Hard filter" must not silently
    widen to the whole library on an unmatchable anchor. These warnings explain WHY
    the pool stayed strict. Only `recommend_playlist` knows the requested count and
    the controls actually present, so warning ownership lives at that call site
    rather than in the filter helper or the prefilter path.
    """
    warnings: list[str] = []
    profile = bound_anchor.spectral_profile if bound_anchor is not None else None
    if bound_anchor is None or profile is None or not _anchor_meets_prerequisites(bound_anchor, gate):
        # Missing colour/energy/profile prerequisite: generated candidates are empty
        # by construction and the strategy cannot offer its guarantee. Emitted
        # unconditionally -- a pool that produced no generated candidate before the
        # filter ran is exactly when the DJ needs to be told why.
        warnings.append(
            f"{gate.strategy_name}: anchor is missing {gate.missing_prerequisite} prerequisite; "
            "no generated candidates were produced"
        )
        return warnings

    # The DJ is told which corner of the library a hard filter locked onto, exactly
    # as `same_genre` reports its bound genre. A gate that narrows the whole pool
    # and says nothing is how an unexpectedly short set becomes a mystery.
    warnings.append(f"{gate.strategy_name} filter applied: {profile.dominant_color}")

    if eligible_generated_count == 0 and generated_before_filter:
        warnings.append(
            f"{gate.strategy_name}: {gate.exclusion_reason} excluded every generated candidate; "
            "returning only preserved controls without widening to unfiltered scoring"
        )
        return warnings

    if gate.reports_shortage and requested_total is not None:
        requested_generated = max(0, requested_total - present_controls)
        if requested_generated and eligible_generated_count < requested_generated:
            warnings.append(
                f"{gate.strategy_name}: strict eligibility left "
                f"{eligible_generated_count} generated candidate(s) for {requested_generated} requested slot(s)"
            )
    return warnings


def _normalized_genre(track: TrackRecord) -> str | None:
    if track.genre is None:
        return None
    genre = track.genre.casefold().strip()
    return genre or None


def _resolve_anchor_energy(applied: AppliedControls) -> int | None:
    if applied.start_path is not None:
        for track in applied.candidate_tracks:
            if track.path == applied.start_path and track.energy_level is not None:
                return track.energy_level
    for track in applied.manual_prefix:
        if track.energy_level is not None:
            return track.energy_level
    for track in applied.candidate_tracks:
        if track.energy_level is not None:
            return track.energy_level
    return None


def _apply_energy_tolerance(
    candidate_tracks: list[TrackRecord],
    strategy: PlaylistStrategy,
    anchor_energy: int,
    preserve_paths: set[str],
) -> tuple[list[TrackRecord], list[str]]:
    tolerance = strategy.energy_tolerance
    if tolerance is None:
        return candidate_tracks, []
    min_energy = anchor_energy - tolerance
    max_energy = anchor_energy + tolerance
    filtered = [
        track
        for track in candidate_tracks
        if track.path in preserve_paths
        or (track.energy_level is not None and min_energy <= track.energy_level <= max_energy)
    ]
    removed = len(candidate_tracks) - len(filtered)
    warnings: list[str] = []
    if removed:
        warnings.append(f"Filtered {removed} track(s) outside {strategy.name} energy tolerance")
    return filtered, warnings


def _sort_by_hint(tracks: list[TrackRecord], strategy: PlaylistStrategy) -> list[TrackRecord]:
    if strategy.sort_hint == "energy_ascending":
        return sorted(
            tracks,
            key=lambda track: (
                track.energy_level is None,
                track.energy_level or 0,
                track.bpm is None,
                track.bpm or 0.0,
                track.path,
            ),
        )
    if strategy.sort_hint == "energy_descending":
        return sorted(
            tracks,
            key=lambda track: (
                track.energy_level is None,
                -(track.energy_level or 0),
                track.bpm is None,
                track.bpm or 0.0,
                track.path,
            ),
        )
    if strategy.sort_hint == "bpm_ascending":
        return sorted(tracks, key=lambda track: (track.bpm is None, track.bpm or 0.0, track.path))
    return sorted(tracks, key=lambda track: track.path)


def _bpm_jump_warning(dropped_count: int, *, suffix: str = "") -> str:
    return (
        "Se descartaron "
        f"{dropped_count} pista(s) generada(s) porque el salto entre BPM vecinos superó el "
        f"{MAX_ADJACENT_BPM_DIFFERENCE_PERCENT:.1f}%{suffix}"
    )


def _bpm_reachable_from(
    tracks: list[TrackRecord],
    anchor_path: str | None,
    *,
    max_bpm_difference_percent: float = MAX_ADJACENT_BPM_DIFFERENCE_PERCENT,
    preserve_paths: set[str] | None = None,
) -> tuple[list[TrackRecord], int]:
    """Keep the candidates a set can actually reach from the anchor."""
    protected = set(preserve_paths or set())
    if anchor_path is not None:
        protected.add(anchor_path)
    passthrough = [item for item in tracks if item.bpm is None or item.path in protected]
    measurable = sorted(
        (item for item in tracks if item.bpm is not None and item.path not in protected),
        key=lambda item: (item.bpm or 0.0, item.path),
    )
    if not measurable:
        return tracks, 0
    anchor = next((item for item in tracks if item.path == anchor_path), None)
    anchored = anchor is not None and anchor.bpm is not None
    line = sorted(
        [*measurable, anchor] if anchored and anchor is not None else measurable,
        key=lambda item: (item.bpm or 0.0, item.path),
    )
    if any(item.tempo_variable for item in line):
        # The window walk below assumes an edge depends on BPM alone; a
        # variable-tempo track breaks that, so use the exact pairwise gate.
        components = _pairwise_bpm_components(line, max_bpm_difference_percent)
        return _keep_bpm_component(tracks, components, anchor_path if anchored else None, passthrough)
    # Folded edges can jump over unrelated sorted tempos (60 -> 120 over 90).
    # Discover real components lazily, skipping positions already visited rather
    # than constructing a quadratic adjacency graph for dense BPM libraries.
    from bisect import bisect_left, bisect_right

    from xfinaudio.recommendation.scoring import HALF_TIME_RATIO_TOLERANCE

    bpms = [item.bpm or 0.0 for item in line]
    successor = list(range(len(line) + 1))

    def unseen(index: int) -> int:
        while successor[index] != index:
            successor[index] = successor[successor[index]]
            index = successor[index]
        return index

    factor = 1.0 + max(0.0, max_bpm_difference_percent) / 100.0
    fold_low = max(2.0 - 2.0 * HALF_TIME_RATIO_TOLERANCE, 2.0 / factor)
    fold_high = min(2.0 + 2.0 * HALF_TIME_RATIO_TOLERANCE, 2.0 * factor)
    components: list[list[TrackRecord]] = []
    for root in range(len(line)):
        if unseen(root) != root:
            continue
        successor[root] = unseen(root + 1)
        component = [line[root]]
        frontier = [root]
        expanded_bpms: set[float] = set()
        while frontier:
            bpm = bpms[frontier.pop()]
            if bpm in expanded_bpms or max_bpm_difference_percent < 0:
                continue
            expanded_bpms.add(bpm)
            windows: list[tuple[float, float]] = []
            if bpm > 0:
                windows = [(bpm / factor, bpm * factor)]
                if fold_low <= fold_high:
                    windows.extend([(bpm / fold_high, bpm / fold_low), (bpm * fold_low, bpm * fold_high)])
            if max_bpm_difference_percent >= 100:
                windows.append((-math.inf, math.inf if bpm <= 0 else 0.0))
            for low, high in windows:
                # A conservative rounding margin cannot invent an edge: the
                # shared comparator is authoritative, including at boundaries.
                low -= abs(low) * 1e-12 if math.isfinite(low) else 0.0
                high += abs(high) * 1e-12 if math.isfinite(high) else 0.0
                stop = bisect_right(bpms, high)
                index = unseen(bisect_left(bpms, low))
                while index < stop:
                    if bpm_difference_percent(bpm, bpms[index]) <= max_bpm_difference_percent:
                        component.append(line[index])
                        frontier.append(index)
                        successor[index] = unseen(index + 1)
                        index = unseen(index)
                    else:
                        # Duplicate BPMs have the same rejected edge. Leave them
                        # unvisited for another component, but inspect it once.
                        index = unseen(bisect_right(bpms, bpms[index]))
        components.append(component)
    return _keep_bpm_component(tracks, components, anchor_path if anchored else None, passthrough)


def _pairwise_bpm_components(line: list[TrackRecord], ceiling: float) -> list[list[TrackRecord]]:
    """Connected components under ``bpm_gate_difference_percent``, in ``line`` order.

    Runs on the whole remaining candidate pool, not a trimmed subset. This
    pairwise path is used only when a variable-tempo track is present, and it is
    quadratic in the pool size then (measured: about 0.72 s for 5 000 tracks with
    one variable track).
    """
    seen = [False] * len(line)
    components: list[list[TrackRecord]] = []
    for root in range(len(line)):
        if seen[root]:
            continue
        seen[root] = True
        component, frontier = [line[root]], [root]
        while frontier and ceiling >= 0:
            current = frontier.pop()
            for index in range(len(line)):
                if not seen[index] and bpm_gate_difference_percent(line[current], line[index]) <= ceiling:
                    seen[index] = True
                    component.append(line[index])
                    frontier.append(index)
        components.append(component)
    return components


def _keep_bpm_component(
    tracks: list[TrackRecord],
    components: list[list[TrackRecord]],
    anchor_path: str | None,
    passthrough: list[TrackRecord],
) -> tuple[list[TrackRecord], int]:
    chosen: list[TrackRecord] | None = None
    if anchor_path is not None:
        chosen = next((part for part in components if any(item.path == anchor_path for item in part)), None)
    if chosen is None:
        chosen = max(components, key=len)
    reachable = {item.path for item in chosen}
    kept = [item for item in tracks if item.path in reachable or item in passthrough]
    return kept, len(tracks) - len(kept)


def _drop_generated_tracks_after_impossible_bpm_jumps(
    tracks: list[TrackRecord],
    *,
    max_bpm_difference_percent: float = MAX_ADJACENT_BPM_DIFFERENCE_PERCENT,
    preserve_paths: set[str] | None = None,
) -> tuple[list[TrackRecord], int]:
    """Drop tracks whose BPM jump from the last kept one is unplayable.

    ``preserve_paths`` shields the DJ's control tracks, as every other filter in
    this module already does. Without it the anchor could be dropped here and
    ``recommend_sequence`` would then reject the whole request with "Unknown
    start_path" -- the gate walks the list in order and compares against the last
    kept track, so whether the anchor survived depended on candidate ordering.
    """
    if len(tracks) < 2:
        return tracks, 0

    protected = preserve_paths or set()
    kept = [tracks[0]]
    dropped_count = 0
    for candidate in tracks[1:]:
        if candidate.path in protected:
            kept.append(candidate)
            continue
        if candidate.bpm is None or kept[-1].bpm is None:
            kept.append(candidate)
            continue
        if bpm_gate_difference_percent(kept[-1], candidate) > max_bpm_difference_percent:
            dropped_count += 1
            continue
        kept.append(candidate)
    return kept, dropped_count


def _vibe_metadata_unavailable(strategy: PlaylistStrategy, tracks: list[TrackRecord]) -> bool:
    if not (strategy.requires_vibe_metadata and strategy.degrade_without_vibe_metadata):
        return False
    return all(not track.genre and not track.tags for track in tracks)


def _score_ordered_tracks(
    tracks: list[TrackRecord],
    config: TransitionScoringConfig,
    cache: dict[tuple, TransitionScore] | None = None,
) -> list[TransitionScore]:
    return [
        score_transition(left, right, weights=config.weights, cache=cache, config=config)
        for left, right in zip(tracks, tracks[1:], strict=False)
    ]


def _spectral_jump_warnings(tracks: list[TrackRecord]) -> list[str]:
    """Summarize adjacent tracks with different dominant spectral colors."""
    shift_counts: dict[tuple[str, str], int] = {}
    for left, right in zip(tracks, tracks[1:], strict=False):
        left_profile = left.spectral_profile
        right_profile = right.spectral_profile
        if left_profile is None or right_profile is None:
            continue
        left_color = left_profile.dominant_color
        right_color = right_profile.dominant_color
        if left_color != right_color:
            key = (left_color, right_color)
            shift_counts[key] = shift_counts.get(key, 0) + 1
    if not shift_counts:
        return []
    summary = ", ".join(
        f"{left}→{right} ({count} {'vez' if count == 1 else 'veces'})" for (left, right), count in shift_counts.items()
    )
    return [f"Cambios espectrales: {summary}"]


__all__ = [
    "COLOR_FILTER_STRATEGIES",
    "PlaylistRecommendation",
    "matches_requested_genre",
    "matches_requested_genre_tag",
    "normalize_requested_genre",
    "prefilter_strategy_candidates",
    "recommend_playlist",
    "insertion_positions",
    "recommendation_extended",
    "recommendation_inserted",
    "recommendation_reordered",
    "recommendation_swapped",
    "recommendation_with_replacement",
    "recommendation_without_paths",
    "rewrite_shortfall_warnings",
]
