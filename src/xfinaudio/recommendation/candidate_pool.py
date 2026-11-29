"""Pure recommendation candidate-pool policy — no Qt dependencies.

Reserved tag namespace: a tag beginning with ``triad:`` (``TRIAD_TAG_PREFIX``,
matched case-insensitively) declares that the track belongs to a rehearsed
cluster — a triad/tanda — named by the casefolded suffix. The convention is the
engine's own and is layered on the ordinary tag channel: Mixed In Key tags, and
the vibe-term/genre handling below, are unaffected. ``track_triad_identities``
reads it; ``scoring`` prices the resulting adjacency bonus.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Mapping

from xfinaudio.library.duplicate_grouping import duplicate_representative_sort_key
from xfinaudio.library.models import TrackRecord
from xfinaudio.metadata.tempo import is_valid_bpm
from xfinaudio.quality.duplicate_tracks import repeated_track_groups
from xfinaudio.recommendation.camelot import score_camelot_transition
from xfinaudio.recommendation.controls import DJControls, preserved_control_paths
from xfinaudio.recommendation.familiarity import FamiliaritySignal
from xfinaudio.recommendation.scoring import TRIAD_TAG_PREFIX, normalized_bpm_pair, track_triad_identities

_DEFAULT_LIMIT = 25
_TEMPO_WINDOW_FRACTION = 0.06

# How many candidates the optimizer gets per track it will actually place.
# Measured on a 10,367-track library with a 30-minute slot at two minutes per
# track (15 tracks): mean transition score ran 0.8811 at a pool of 50, 0.8936 at
# 80, 0.9057 at 120. More options genuinely help -- the earlier reading that
# quality peaked at 50 came from trimming to a fixed count of 10, not from
# filling a slot.
_CANDIDATES_PER_PLACED_TRACK = 8
# Past this the gain stops paying: a pool of 160 scored 0.9083 against 0.9057 at
# 120, a third of a percent, for 2.33s per set against 0.93s.
_MAX_POOL = 150
_MIN_POOL = 25


def pool_size_for_slot(*, slot_minutes: float, played_seconds_per_track: float) -> int:
    """Return how many candidates to gather for a slot of this length.

    A fixed pool cannot serve both a 30-minute and a 3-hour set: at 50 the track
    count bottomed out at 11 whatever the slot, because compatible candidates
    ran out before the slot filled.
    """
    expected_tracks = max(1.0, slot_minutes * 60 / max(played_seconds_per_track, 1.0))
    return int(min(_MAX_POOL, max(_MIN_POOL, expected_tracks * _CANDIDATES_PER_PLACED_TRACK)))


# Familiarity boost cap: transition scores live in [0, 1], so the opt-in
# per-track boost is capped at 5% of that range. The pool's base ranking is
# rescaled to rank fractions (adjacent ranks differ by 1/n), so a capped
# track can climb at most ~5% of the candidate-list depth — it can perturb
# the tail of the ranking but never dominate the compatibility gates.
_FAMILIARITY_ADJUSTMENT_CAP = 0.05


def _track_vibe_terms(track: TrackRecord) -> set[str]:
    values = [*track.tags]
    if track.genre:
        values.extend(track.genre.split(","))
        values.append(track.genre)
    return {v.strip().casefold() for v in values if v.strip()}


def _camelot_key_bucket(track_key: str | None, anchor_tracks: list[TrackRecord]) -> int:
    if track_key is None:
        return 5

    scores: list[float] = []
    for anchor in anchor_tracks:
        if anchor.camelot_key is None:
            continue
        try:
            scores.append(score_camelot_transition(anchor.camelot_key, track_key))
        except ValueError:
            continue

    score = max(scores, default=0.0)
    if score >= 0.90:
        return 0
    if score >= 0.85:
        return 1
    if score >= 0.70:
        return 2
    if score >= 0.60:
        return 3
    return 4


def _track_similarity_key(
    anchor_terms: set[str],
    anchor_tracks: list[TrackRecord],
    track: TrackRecord,
) -> tuple[int, int, int, float, float, str]:
    terms = _track_vibe_terms(track)
    overlap_count = len(anchor_terms & terms)
    bpm_distance = min(
        (_bpm_distance(track.bpm or 0.0, a.bpm or 0.0) for a in anchor_tracks if a.bpm is not None),
        default=9999.0,
    )
    energy_distance = min(
        (abs((track.energy_level or 0) - (a.energy_level or 0)) for a in anchor_tracks if a.energy_level is not None),
        default=9999,
    )

    if bpm_distance <= 3.0:
        bpm_bucket = 0
    elif bpm_distance <= 6.0:
        bpm_bucket = 1
    else:
        bpm_bucket = 2

    key_bucket = _camelot_key_bucket(track.camelot_key, anchor_tracks)

    return (bpm_bucket, key_bucket, -overlap_count, float(energy_distance), bpm_distance, track.path)


def _bpm_distance(left_bpm: float, right_bpm: float) -> float:
    left_bpm, right_bpm = normalized_bpm_pair(left_bpm, right_bpm)
    return abs(left_bpm - right_bpm)


def anchor_preflight_warnings(controls: DJControls | None, scanned_records: list[TrackRecord]) -> list[str]:
    """Return user-facing warnings for control anchors that can't be used.

    A start/end/manual track that is missing from the scanned library or is
    incomplete (missing required metadata) cannot anchor a recommendation. Surfacing
    this BEFORE generating explains why the result ignores those tracks, instead of
    leaving the user to guess. Pure and side-effect free.
    """
    if controls is None:
        return []
    by_path = {record.path: record for record in scanned_records}

    def _label(path: str) -> str:
        record = by_path.get(path)
        if record is not None and record.title:
            return record.title
        return path.rsplit("/", 1)[-1]

    def _usable(path: str) -> bool:
        record = by_path.get(path)
        return record is not None and record.metadata_status == "complete"

    warnings: list[str] = []
    for label, path in (("Start", controls.start_path), ("End", controls.end_path)):
        if path is not None and not _usable(path):
            warnings.append(f'{label} track "{_label(path)}" is incomplete or unavailable and will be ignored.')

    incomplete_manual = [path for path in controls.manual_order_paths if not _usable(path)]
    if incomplete_manual:
        warnings.append(
            f"{len(incomplete_manual)} manually-ordered track(s) are incomplete or unavailable and will be ignored."
        )
    return warnings


def dedupe_recommendation_duplicates(
    records: list[TrackRecord], controls: DJControls | None, *, protected_path: str | None = None
) -> list[TrackRecord]:
    """Collapse near-duplicate title+artist versions to one representative each.

    Groups exactly what the readiness repeat check flags
    (`xfinaudio.quality.duplicate_tracks.repeated_track_groups`, T11): the
    candidate-pool key `playlist_duplicate_group_key` plus a folded doubled
    title, a tolerated artist typo and the damaged-title recording rule, so a
    generated list can never start out with a flagged repeat. That key is
    STRICTER than the Library screen's display-only duplicate filter's
    grouping key: parenthetical descriptor content is ignored entirely, so
    e.g. "Too Hot (Clean)" and "Too Hot (Single Version)" are the same song
    for candidate-pool purposes (maintainer decision 2026-07-20). The Library
    display filter keeps using the conservative key unchanged. Control tracks
    (locked, manual-order, start, end) are never removed: when a duplicate
    group contains one or more control tracks, all controls in the group
    survive and only non-control siblings are suppressed. Otherwise the
    representative is chosen deterministically via
    `duplicate_representative_sort_key` (complete status first, fewer missing
    fields, shorter title, path as final tiebreak). Order-preserving: the
    result keeps the original relative order of surviving records.

    Only `metadata_status == "complete"` records are grouped/suppressed;
    incomplete records (including incomplete control tracks) pass through
    untouched. `build_recommendation_pool` already drops incomplete records
    entirely (including incomplete controls, which never make it into its
    priority set), so letting an incomplete control "win" a group here would
    silently suppress its complete non-control sibling and then lose the
    song outright downstream — this is the exact defect this restriction
    prevents.
    """
    if controls is not None:
        records = [record for record in records if record.path not in controls.excluded_paths]
    preserve = preserved_control_paths(controls) if controls is not None else set()
    # A bound colour-gate anchor is a protected identity: it must survive
    # dedupe intact so a duplicate sibling can never become the representative
    # and silently replace the anchor. It is protected WITHOUT becoming a control
    # (no start_path conversion, no playlist-order change).
    if protected_path is not None:
        preserve = preserve | {protected_path}

    complete = [record for record in records if record.metadata_status == "complete"]
    groups = [[complete[index] for index in members] for members in repeated_track_groups(complete)]

    suppressed: set[str] = set()
    for group in groups:
        controls_in_group = [r for r in group if r.path in preserve]
        if controls_in_group:
            keep_paths = {r.path for r in controls_in_group}
        else:
            representative = min(
                group,
                key=lambda r: duplicate_representative_sort_key(
                    is_complete=r.metadata_status == "complete",
                    missing_field_count=len(r.missing_required_fields),
                    title=r.title or "",
                    path=r.path,
                ),
            )
            keep_paths = {representative.path}
        for record in group:
            if record.path not in keep_paths:
                suppressed.add(record.path)

    return [r for r in records if r.path not in suppressed]


def _interleave_by_energy(tracks: list[TrackRecord], limit: int) -> list[TrackRecord]:
    """Take from each energy level in turn, best-ranked first within each level.

    Similarity ranking alone fills the pool with the anchor's own energy: on a
    real library an E7 anchor produced a 120-track pool that was 80% level 7,
    leaving the arc nothing to shape. Round-robin guarantees the ends of the
    range survive, at the cost of some average transition quality -- a set with
    no dynamics is the worse trade.
    """
    by_level: dict[int, list[TrackRecord]] = {}
    unknown: list[TrackRecord] = []
    for candidate in tracks:
        if candidate.energy_level is None:
            unknown.append(candidate)
        else:
            by_level.setdefault(candidate.energy_level, []).append(candidate)

    interleaved: list[TrackRecord] = []
    queues = [by_level[level] for level in sorted(by_level)]
    position = 0
    while len(interleaved) < limit and any(position < len(queue) for queue in queues):
        for queue in queues:
            if position < len(queue):
                interleaved.append(queue[position])
                if len(interleaved) >= limit:
                    break
        position += 1
    if len(interleaved) < limit:
        interleaved.extend(unknown[: limit - len(interleaved)])
    return interleaved


def _valid_bpm(track: TrackRecord) -> float | None:
    bpm = track.bpm
    if bpm is not None and is_valid_bpm(bpm):
        return bpm
    return None


def _valid_bpms(tracks: list[TrackRecord]) -> list[float]:
    values: list[float] = []
    for track in tracks:
        bpm = _valid_bpm(track)
        if bpm is not None:
            values.append(bpm)
    return values


def _tempo_window(center: float) -> tuple[float, float]:
    margin = center * _TEMPO_WINDOW_FRACTION
    epsilon = abs(center) * 1e-12
    return center - margin - epsilon, center + margin + epsilon


def _densest_tempo_center(tracks: list[TrackRecord]) -> float | None:
    bpms = sorted(_valid_bpms(tracks))
    if not bpms:
        return None

    def membership_count(center: float) -> int:
        low, high = _tempo_window(center)
        return bisect_right(bpms, high) - bisect_left(bpms, low)

    # Equal-sized neighbourhoods choose their lower BPM value.
    return min(sorted(set(bpms)), key=lambda center: (-membership_count(center), center))


def _tempo_distance_key(center: float, track: TrackRecord) -> tuple[float, float, str]:
    bpm = _valid_bpm(track)
    if bpm is None:
        return float("inf"), float("inf"), track.path
    return abs(bpm - center), bpm, track.path


def _tempo_coherent_pool(
    tracks: list[TrackRecord],
    limit: int,
    *,
    spread_energy: bool,
) -> list[TrackRecord]:
    if limit <= 0:
        return []
    center = _densest_tempo_center(tracks)
    if center is None:
        if spread_energy:
            return _interleave_by_energy(tracks, limit)
        return tracks[:limit]

    low, high = _tempo_window(center)
    inside: list[TrackRecord] = []
    outside: list[TrackRecord] = []
    for track in tracks:
        bpm = _valid_bpm(track)
        if bpm is not None and low <= bpm <= high:
            inside.append(track)
        else:
            outside.append(track)

    pool = _interleave_by_energy(inside, limit)
    if len(pool) < limit:
        nearest = sorted(outside, key=lambda track: _tempo_distance_key(center, track))
        pool.extend(nearest[: limit - len(pool)])
    return pool[:limit]


def build_recommendation_pool(
    scanned_records: list[TrackRecord],
    controls: DJControls | None,
    limit: int = _DEFAULT_LIMIT,
    *,
    spread_energy: bool = False,
    protected_path: str | None = None,
    familiarity: Mapping[str, FamiliaritySignal] | None = None,
    familiarity_weight: float = 0.0,
) -> list[TrackRecord]:
    """Return an interactive-size recommendation pool while preserving control tracks at the front.

    ``spread_energy`` fills the remaining slots by taking from each energy level
    in turn rather than purely by similarity, so strategies that trace an arc
    have material at both ends of the range. Off by default: strategies that
    hold one level want the concentrated pool.

    With no complete control track, the pool instead comes from the densest
    ±6% BPM neighbourhood of the eligible tracks, interleaved by energy and
    filled, when short, with the nearest BPM outliers. Pools with controls keep
    their existing ranking.

    ``protected_path`` is a bound colour-gate anchor that must survive the
    cap. It is retained WITHOUT being promoted to a control (its playlist-order
    position is unchanged); it simply cannot be trimmed away by the interactive
    cap, so downstream final enforcement can still bind it.

    ``familiarity``/``familiarity_weight`` are the opt-in preference signal
    (Plan 3 T3): aggregated Serato play/crate evidence plus a weight (typically
    ``ScoringWeights.familiarity``). Both must be provided for any effect —
    when the mapping is None/empty or the weight is <= 0, behavior is
    byte-identical to the pre-familiarity pool. When opted in, played tracks
    get a bounded boost (normalized play count, capped at 5% of the [0, 1]
    score range) that only REORDERS candidates within one similarity class;
    pool membership is never changed, so familiarity never blocks a track.
    """
    pool = _build_recommendation_pool(
        scanned_records,
        controls,
        limit,
        spread_energy=spread_energy,
        familiarity=familiarity,
        familiarity_weight=familiarity_weight,
    )
    if controls is not None and protected_path in controls.excluded_paths:
        return pool
    if protected_path is None or any(track.path == protected_path for track in pool):
        return pool
    protected = next((track for track in scanned_records if track.path == protected_path), None)
    if protected is None or protected.metadata_status != "complete":
        return pool
    if not pool:
        return [protected]
    # Keep the anchor by displacing the last TRIMMABLE slot, preserving the existing
    # relative order of everything else. A pool made entirely of controls has no
    # such slot: controls must remain present, and evicting one would make
    # `apply_controls` reject the request downstream. The anchor simply is not
    # retained then -- the colour gate already fails closed on a missing anchor.
    preserve = preserved_control_paths(controls) if controls is not None else set()
    trimmable = [index for index, record in enumerate(pool) if record.path not in preserve]
    if not trimmable:
        return pool
    displaced = trimmable[-1]
    return [*pool[:displaced], *pool[displaced + 1 :], protected]


def _build_recommendation_pool(
    scanned_records: list[TrackRecord],
    controls: DJControls | None,
    limit: int = _DEFAULT_LIMIT,
    *,
    spread_energy: bool = False,
    familiarity: Mapping[str, FamiliaritySignal] | None = None,
    familiarity_weight: float = 0.0,
) -> list[TrackRecord]:
    complete_records = [
        r
        for r in scanned_records
        if r.metadata_status == "complete" and (controls is None or r.path not in controls.excluded_paths)
    ]

    priority_paths: list[str] = []
    if controls is not None:
        priority_paths.extend(controls.manual_order_paths)
        if controls.start_path is not None:
            priority_paths.append(controls.start_path)
        if controls.end_path is not None:
            priority_paths.append(controls.end_path)
        priority_paths.extend(sorted(controls.locked_paths))

    unique_priority_paths = list(dict.fromkeys(priority_paths))
    by_path = {r.path: r for r in complete_records}
    priority_records = [by_path[p] for p in unique_priority_paths if p in by_path]
    priority_set = {r.path for r in priority_records}
    remaining_slots = max(0, limit - len(priority_records))
    remaining_records = [r for r in complete_records if r.path not in priority_set]

    if remaining_slots == 0:
        return priority_records
    if not priority_records:
        return _tempo_coherent_pool(remaining_records, remaining_slots, spread_energy=spread_energy)

    anchor_terms = set().union(*(_track_vibe_terms(r) for r in priority_records))
    if not anchor_terms:
        if spread_energy:
            return [*priority_records, *_interleave_by_energy(remaining_records, remaining_slots)]
        return [*priority_records, *remaining_records[:remaining_slots]]

    terms_by_path = {r.path: _track_vibe_terms(r) for r in remaining_records}
    compatible = [r for r in remaining_records if anchor_terms & terms_by_path[r.path]]
    compatible_paths = {r.path for r in compatible}
    fallback = [r for r in remaining_records if r.path not in compatible_paths]
    compatible = sorted(compatible, key=lambda r: _track_similarity_key(anchor_terms, priority_records, r))
    fallback = sorted(fallback, key=lambda r: _track_similarity_key(anchor_terms, priority_records, r))
    compatible = _familiarity_adjusted(compatible, familiarity, familiarity_weight)
    fallback = _familiarity_adjusted(fallback, familiarity, familiarity_weight)
    if spread_energy:
        ranked = _interleave_by_energy([*compatible, *fallback], remaining_slots)
        return [*priority_records, *ranked][:limit]
    return [*priority_records, *compatible, *fallback][:limit]


def _familiarity_adjusted(
    ranked: list[TrackRecord],
    familiarity: Mapping[str, FamiliaritySignal] | None,
    familiarity_weight: float,
) -> list[TrackRecord]:
    """Re-rank one similarity class by rank fraction plus a bounded familiarity boost.

    Opt-in: with ``familiarity`` None/empty or ``familiarity_weight <= 0`` the
    input list is returned UNCHANGED (the same object), so the default pool is
    byte-identical to the pre-familiarity behavior. When opted in, the base
    score is the track's similarity-rank fraction (1.0 for the best-ranked
    candidate, decreasing by 1/n per rank — monotone with the existing
    ordering, so a zero boost would be a no-op) plus
    ``min(familiarity_weight * play_count / max_play_count,
    _FAMILIARITY_ADJUSTMENT_CAP)``. The sort is stable, so equal boosts
    preserve the existing similarity order.

    Familiarity NEVER blocks a track: this only reorders within one similarity
    class — membership, size, and the compatible/fallback split are untouched,
    and control/priority tracks are never ranked here at all.
    """
    if not familiarity or not ranked:
        return ranked
    if not (familiarity_weight > 0):  # excludes 0 and NaN — negative is rejected upstream
        return ranked
    max_play_count = max(
        (signal.play_count for signal in (familiarity.get(record.path) for record in ranked) if signal is not None),
        default=0,
    )
    if max_play_count <= 0:
        return ranked
    count = len(ranked)

    def _adjusted_score(position_score: float, path: str) -> float:
        signal = familiarity.get(path)
        if signal is None or signal.play_count <= 0:
            return position_score
        boost = min(familiarity_weight * signal.play_count / max_play_count, _FAMILIARITY_ADJUSTMENT_CAP)
        return position_score + boost

    decorated = [(record, 1.0 - position / count) for position, record in enumerate(ranked)]
    ranked_decorated = sorted(decorated, key=lambda item: -_adjusted_score(item[1], item[0].path))
    return [record for record, _ in ranked_decorated]


# ``track_triad_identities`` and ``TRIAD_TAG_PREFIX`` are defined in ``scoring``
# (the lower layer: this module already imports it) and re-exported here so the
# pool-facing API carries the reserved-namespace contract with it.
__all__ = [
    "TRIAD_TAG_PREFIX",
    "anchor_preflight_warnings",
    "build_recommendation_pool",
    "dedupe_recommendation_duplicates",
    "pool_size_for_slot",
    "track_triad_identities",
]
