"""Application boundary for desktop recommendation candidate planning."""

from __future__ import annotations

from dataclasses import dataclass, field

from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.candidate_pool import (
    build_recommendation_pool,
    dedupe_recommendation_duplicates,
    pool_size_for_slot,
)
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.energy_arc import traces_an_arc
from xfinaudio.recommendation.loudness_policy import DEFAULT_LOUDNESS_BAND, LoudnessBand
from xfinaudio.recommendation.playlist_service import (
    COLOR_FILTER_STRATEGIES,
    prefilter_strategy_candidates,
    resolve_color_anchor_path,
)

# The slot-sized pool rule lives in `recommendation.candidate_pool` so the prep
# variants re-cut their pools with the same size; it is re-exported here for the
# desktop adapters that already import it from this boundary.


@dataclass(frozen=True)
class RecommendationCandidateContext:
    """Candidate pool plus the bound colour-gate anchor identity.

    The exported `plan_recommendation_candidates` keeps returning a plain list for
    every caller and strategy. Only the colour strategies need the bound anchor
    path transported alongside the records, so it goes through this seam instead
    of changing the public list contract.
    """

    records: list[TrackRecord] = field(default_factory=list)
    color_anchor_path: str | None = None


def plan_recommendation_candidates(
    *,
    scanned_records: list[TrackRecord],
    controls: DJControls | None,
    limit: int,
    strategy_name: str | None = None,
    loudness_band: LoudnessBand = DEFAULT_LOUDNESS_BAND,
    protected_path: str | None = None,
    spread_energy: bool | None = None,
) -> list[TrackRecord]:
    """Return the interactive recommendation candidate pool for desktop adapters.

    When ``strategy_name`` is provided, the strategy's hard filters run over the
    FULL library before the interactive cap, so the capped pool contains
    strategy-viable candidates instead of arbitrary scan-order ones.

    Every group of tracks the readiness repeat check would flag is collapsed to
    one representative BEFORE the interactive cap
    (`dedupe_recommendation_duplicates`, grouping with
    `quality.duplicate_tracks.repeated_track_groups`, T11). That covers a doubled
    title, an artist typo and a damaged-title copy of one recording, not only an
    equal title+artist key. So the capped pool spends its slots on distinct songs
    and a generated list never starts out flagged. Control tracks are never
    removed by this step.

    ``protected_path`` carries an already-bound colour-gate anchor into a
    narrower pool so it survives dedupe and the cap without being re-resolved.
    It is inert for non-colour strategies and when unset.

    ``spread_energy`` overrides the arc decision taken from ``strategy_name`` alone.
    Prep passes its intent's decision, where the slot role wins over the strategy,
    so the upstream cut keeps the energy range the variant's own re-cut needs.
    """
    if strategy_name in COLOR_FILTER_STRATEGIES:
        return plan_recommendation_candidate_context(
            scanned_records=scanned_records,
            controls=controls,
            limit=limit,
            strategy_name=strategy_name,
            loudness_band=loudness_band,
            protected_path=protected_path,
            spread_energy=spread_energy,
        ).records
    pool_source = scanned_records
    if strategy_name is not None:
        pool_source = prefilter_strategy_candidates(
            scanned_records, strategy_name, controls, loudness_band=loudness_band
        )
    pool_source = dedupe_recommendation_duplicates(pool_source, controls)
    # A strategy that traces an arc needs candidates at both ends of the energy
    # range; similarity ranking alone would hand it the anchor's own level.
    spread = spread_energy
    if spread is None:
        spread = traces_an_arc(strategy_name) if strategy_name is not None else False
    return build_recommendation_pool(pool_source, controls, limit, spread_energy=spread, protected_path=protected_path)


def plan_recommendation_candidate_context(
    *,
    scanned_records: list[TrackRecord],
    controls: DJControls | None,
    limit: int,
    strategy_name: str,
    loudness_band: LoudnessBand = DEFAULT_LOUDNESS_BAND,
    protected_path: str | None = None,
    spread_energy: bool | None = None,
) -> RecommendationCandidateContext:
    """Plan a colour-strategy pool and bind an immutable anchor identity.

    The anchor path is resolved from the pre-anchor pool ONCE and protected
    through dedupe and the interactive cap, so a duplicate sibling can never
    replace it and the cap can never trim it. `recommend_playlist` then binds that
    exact path in final enforcement instead of re-resolving from the reshaped
    pool — which is what stops the second gate pass emptying a pool the first pass
    had already narrowed for a different anchor.

    ``protected_path`` is an anchor already bound from a wider pool. It is used
    verbatim so a genre-focused sibling pool cannot rebind a different one.
    """
    anchor_path = protected_path
    if anchor_path is None:
        anchor_path = resolve_color_anchor_path(scanned_records, strategy_name, controls, loudness_band=loudness_band)
    pool_source = prefilter_strategy_candidates(scanned_records, strategy_name, controls, loudness_band=loudness_band)
    pool_source = dedupe_recommendation_duplicates(pool_source, controls, protected_path=anchor_path)
    spread = traces_an_arc(strategy_name) if spread_energy is None else spread_energy
    records = build_recommendation_pool(pool_source, controls, limit, spread_energy=spread, protected_path=anchor_path)
    return RecommendationCandidateContext(records=records, color_anchor_path=anchor_path)


__all__ = [
    "RecommendationCandidateContext",
    "plan_recommendation_candidate_context",
    "plan_recommendation_candidates",
    "pool_size_for_slot",
]
