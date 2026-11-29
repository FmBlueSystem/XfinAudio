"""Transparent deterministic transition scoring for TrackRecord pairs."""

from __future__ import annotations

from collections.abc import Collection
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from xfinaudio.audio.key_estimate import key_doubt_alternatives, key_doubt_text
from xfinaudio.audio.spectral_profile import score_spectral_similarity
from xfinaudio.audio.tonal_profile import tiv_compatibility
from xfinaudio.library.models import TrackRecord
from xfinaudio.metadata.tempo import is_valid_bpm
from xfinaudio.recommendation.camelot import (
    BoostRule,
    is_energy_boost,
    score_camelot_transition,
    shift_camelot_key,
)


class ScoringWeights(BaseModel):
    """Relative component weights for transition scoring."""

    model_config = ConfigDict(frozen=True)

    harmonic: float = 0.40
    bpm: float = 0.25
    energy: float = 0.25
    tags: float = 0.10
    spectral: float = 0.10
    danceability: float = 0.0
    spectral_edge: float = 0.0
    # Continuous audio-derived tonal compatibility (Harmonic core v2). The
    # component is the cosine similarity of the two tracks' 6-dimensional Tonal
    # Interval Vectors, so it measures signal-level harmonic fit rather than a
    # discrete Camelot-neighbourhood lookup. Disabled by default (0.0, the
    # spectral_edge/familiarity precedent): with the default weight every
    # transition score stays byte-identical, and the A/B harness turns it on
    # per arm through ``weights_override``.
    tonal: float = 0.0
    # Opt-in familiarity preference signal (Plan 3 T3). Familiarity is a
    # PER-TRACK signal, not a transition-pair component, so it is deliberately
    # NOT in SCORED_COMPONENTS: _weighted_total normalizes by the sum of
    # SCORED_COMPONENTS weights, which this field therefore does not change —
    # with the 0.0 default every transition score stays byte-identical, and a
    # nonzero value is still inert here. The weight is consumed at the
    # candidate-pool seam (build_recommendation_pool's ``familiarity_weight``)
    # where production wiring passes this field's value. It is never negative
    # (validated with the other components) and never blocks a track.
    familiarity: float = 0.0
    # Rehearsed-together triad/tanda adjacency (Engine pack slice 2, T1). A
    # triad is a short cluster of tracks the DJ has actually played together, so
    # a shared identity is direct evidence that this junction has been heard by
    # ear. Provenance rides the reserved ``triad:`` tag namespace, read by
    # ``track_triad_identities``.
    #
    # It joins the MIXABILITY axis, not compatibility: adjacency/momentum
    # answers "can these two be joined right now" (like bpm/energy/
    # spectral_edge), while compatibility asks whether two tracks belong in the
    # same set -- which sharing a rehearsal says nothing about.
    #
    # Disabled by default (0.0, the spectral_edge/tonal/familiarity precedent):
    # with the default weight every transition score stays byte-identical, and
    # the A/B harness turns it on per arm through ``weights_override``. It is a
    # bonus and never a gate: unrehearsed pairs score neutral, not bad.
    triad: float = 0.0

    @model_validator(mode="after")
    def validate_weights(self) -> ScoringWeights:
        """Ensure weights are non-negative and at least one component is enabled."""
        weights = tuple(getattr(self, name) for name in type(self).model_fields)
        if any(weight < 0 for weight in weights):
            raise ValueError("component weights cannot be negative")
        if sum(weights) <= 0:
            raise ValueError("total weight must be greater than zero")
        return self


class TransitionScore(BaseModel):
    """Score and human-readable explanation for a track transition."""

    model_config = ConfigDict(frozen=True)

    left_path: str
    right_path: str
    total_score: float
    compatibility_score: float | None = None
    mixability_score: float | None = None
    component_scores: dict[str, float]
    explanations: list[str]
    warnings: list[str]


class ThresholdScore(BaseModel):
    """Score returned when a numeric transition delta is within a threshold."""

    model_config = ConfigDict(frozen=True)

    max_delta: float = Field(ge=0.0)
    score: float = Field(ge=0.0, le=1.0)


class KeyShiftConfig(BaseModel):
    """Optional chromatic key shifts applied only while scoring a transition."""

    model_config = ConfigDict(frozen=True)

    left_semitones: int = 0
    right_semitones: int = 0


class TransitionScoringConfig(BaseModel):
    """Configurable scoring policy with defaults matching existing behavior."""

    model_config = ConfigDict(frozen=True)

    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    bpm_thresholds: tuple[ThresholdScore, ...] = (
        ThresholdScore(max_delta=2.0, score=1.0),
        ThresholdScore(max_delta=4.0, score=0.75),
        ThresholdScore(max_delta=8.0, score=0.5),
    )
    energy_thresholds: tuple[ThresholdScore, ...] = (
        ThresholdScore(max_delta=1.0, score=1.0),
        ThresholdScore(max_delta=2.0, score=0.7),
        ThresholdScore(max_delta=3.0, score=0.4),
    )
    required_fields: tuple[str, ...] = ("camelot_key", "bpm", "energy_level")
    score_curve: Literal["threshold", "fuzzy"] = "threshold"
    key_shift: KeyShiftConfig = Field(default_factory=KeyShiftConfig)
    spectral_cohesion: float = Field(default=0.0, ge=0.0, le=1.0)


# Every component _weighted_total accounts for, present or not.
SCORED_COMPONENTS = (
    "harmonic",
    "bpm",
    "energy",
    "tags",
    "spectral",
    "danceability",
    "spectral_edge",
    "tonal",
    "triad",
)
# Compatibility asks whether tracks belong in the same set; mixability asks
# whether they can be joined. The latter already has hand-rolled checks in
# quality/dj_readiness.py's _bpm_continuity_check/_energy_continuity_check.
COMPATIBILITY_COMPONENTS = ("harmonic", "tags", "danceability", "spectral", "tonal")
# ``triad`` is here, not in compatibility: a rehearsed junction says the two
# tracks can be joined, not that they belong to the same kind of set.
MIXABILITY_COMPONENTS = ("bpm", "energy", "spectral_edge", "triad")
# Score for a component that cannot be evaluated: midway between a known
# mismatch (0.0) and a known match (1.0), so absent metadata neither rewards
# nor punishes.
NEUTRAL_COMPONENT_SCORE = 0.5

DEFAULT_WEIGHTS = ScoringWeights()
DEFAULT_SCORING_CONFIG = TransitionScoringConfig(weights=DEFAULT_WEIGHTS, score_curve="fuzzy", spectral_cohesion=0.0)
REQUIRED_FIELDS = DEFAULT_SCORING_CONFIG.required_fields


def transition_scoring_config(weights: ScoringWeights, *, spectral_cohesion: float) -> TransitionScoringConfig:
    """The one config every playlist-scoring path builds (T2/S4).

    Generation, the count cap, every review edit and the saved/edit assessment
    must score with the user's spectral cohesion, or a fresh list's stored scores
    differ from the scores an immediate no-op rescore produces. ``spectral_cohesion``
    is keyword-required so a call site cannot silently fall back to 0.0.
    """
    return TransitionScoringConfig(weights=weights, spectral_cohesion=spectral_cohesion)


# Reserved tag namespace for triad/tanda provenance (Engine pack slice 2, T1): a
# tag starting with this prefix marks the track as a member of the rehearsed
# cluster named by the suffix. Mixed In Key's own tag fields are unaffected --
# this is an engine convention layered on the existing tag channel.
TRIAD_TAG_PREFIX = "triad:"


def track_triad_identities(track: TrackRecord) -> frozenset[str]:
    """Return the triad/tanda identities a track declares, read from its tags.

    A triad is a short cluster of tracks the DJ rehearsed together. Provenance
    rides the existing tag channel under a reserved prefix: the tag
    ``triad:a7f3`` declares membership of the cluster whose identity is
    ``a7f3``. The prefix match is case-insensitive and the identity is
    casefolded, so ``TRIAD:A7F3`` and ``triad:a7f3`` name the same cluster -- tag
    text arrives in both spellings from different writers. A track may carry
    several identities, because it can sit in several rehearsed clusters.

    Only ``TrackRecord.tags`` is read. Genre is a free-text field the candidate
    pool also splits into vibe terms, and reading provenance out of it would let
    ordinary genre text invent clusters. A ``triad:`` tag with an empty suffix
    names nothing and is ignored: treating it as an identity would declare every
    such track rehearsed with every other one.

    Defined here rather than in ``candidate_pool`` because scoring is the lower
    layer -- ``candidate_pool`` already imports this module -- and the
    component below needs it. ``candidate_pool`` re-exports it as part of the
    pool-facing API.
    """
    identities: set[str] = set()
    for tag in track.tags:
        candidate = tag.strip()
        if candidate[: len(TRIAD_TAG_PREFIX)].casefold() != TRIAD_TAG_PREFIX:
            continue
        identity = candidate[len(TRIAD_TAG_PREFIX) :].strip().casefold()
        if identity:
            identities.add(identity)
    return frozenset(identities)


def score_transition(
    left: TrackRecord,
    right: TrackRecord,
    weights: ScoringWeights | None = None,
    boost_rules: Collection[BoostRule] | None = None,
    config: TransitionScoringConfig | None = None,
    cache: dict[tuple, TransitionScore] | None = None,
) -> TransitionScore:
    """Score the musical compatibility from one track to the next.

    When ``cache`` is provided, results are memoized by an identity-based key
    ``(left.path, right.path, id(weights), id(config), id(boost_rules))``. The
    cache is owned by the caller (session-scoped per ``recommend_playlist``
    call); ``score_transition`` itself stays pure and stateless.
    """
    cache_key = (left.path, right.path, id(weights), id(config), id(boost_rules)) if cache is not None else None
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    def _store(result: TransitionScore) -> TransitionScore:
        if cache is not None and cache_key is not None:
            cache[cache_key] = result
        return result

    scoring_config = config or DEFAULT_SCORING_CONFIG
    effective_weights = _effective_weights(weights, scoring_config)
    warnings = _metadata_warnings(left, right, scoring_config.required_fields)
    if warnings:
        return _store(
            TransitionScore(
                left_path=left.path,
                right_path=right.path,
                total_score=0.0,
                component_scores={},
                explanations=[],
                warnings=warnings,
            )
        )

    try:
        left_key = _shifted_key(left.camelot_key or "", scoring_config.key_shift.left_semitones)
        right_key = _shifted_key(right.camelot_key or "", scoring_config.key_shift.right_semitones)
        harmonic_score = score_camelot_transition(left_key, right_key, boost_rules)
        doubts = [
            (label, key_doubt_alternatives(track.camelot_key, track.key_estimate))
            for label, track in (("pista izquierda", left), ("pista derecha", right))
        ]
        if any(alternatives for _, alternatives in doubts):
            harmonic_score *= KEY_DOUBT_HARMONIC_FACTOR
    except ValueError:
        return _store(
            TransitionScore(
                left_path=left.path,
                right_path=right.path,
                total_score=0.0,
                component_scores={},
                explanations=[],
                warnings=_invalid_camelot_warnings(left, right),
            )
        )

    energy_delta, used_energy_handoff = effective_energy_delta(left, right)
    # A variable-tempo track has no single exact BPM, so its pairs are kept and
    # compared with extra tolerance instead of being scored as an exact tempo.
    bpm_allowance = variable_tempo_bpm_allowance(left, right)
    variable_tempo = bool(bpm_allowance)
    component_scores = {
        "harmonic": harmonic_score,
        "bpm": _score_bpm(left.bpm or 0.0, right.bpm or 0.0, scoring_config, allowance=bpm_allowance),
        "energy": _score_energy(energy_delta, scoring_config),
    }
    explanations = [
        f"Harmonic compatibility score is {component_scores['harmonic']:.2f}",
        f"BPM difference is {bpm_difference_percent(left.bpm or 0.0, right.bpm or 0.0):.2f}%",
        (
            f"Energy handoff (out→in) difference is {energy_delta:g}"
            if used_energy_handoff
            else f"Energy level difference is {energy_delta:g}"
        ),
    ]
    warnings.extend(
        f"Tonalidad dudosa en la {label}: {key_doubt_text(alternatives)}; "
        f"la compatibilidad armónica cuenta al {KEY_DOUBT_HARMONIC_FACTOR:.0%}"
        for label, alternatives in doubts
        if alternatives
    )
    if variable_tempo:
        explanations.append(
            f"Tempo variable: BPM compared with {VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT:g} points of extra tolerance"
        )
        warnings.extend(
            f"Tempo variable en la {label}: su BPM cambia dentro del tema; "
            f"se comparó con {VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT:g} puntos de tolerancia extra"
            for label, track in (("pista izquierda", left), ("pista derecha", right))
            if track.tempo_variable
        )
    explanations.extend(
        _key_shift_explanations(
            left.camelot_key or "",
            right.camelot_key or "",
            left_key,
            right_key,
            scoring_config.key_shift,
        )
    )
    if is_energy_boost(left_key, right_key):
        interval = "a semitone" if shift_camelot_key(left_key, 1) == right_key else "a whole step"
        explanations.append(
            f"Energy boost {left_key} → {right_key}: {interval} up lifts the floor, "
            "but cut rather than blend — overlapping these keys clashes"
        )

    tag_score = _score_tags(left, right)
    if tag_score is None:
        warnings.append("Puntuación de etiquetas no disponible; ambas pistas no tienen etiquetas ni género")
    else:
        component_scores["tags"] = tag_score[0]
        explanations.append(f"Tag overlap is {tag_score[1]}/{tag_score[2]}")
        if tag_score[1] == 0:
            warnings.append("Discrepancia de género/etiquetas: sin género, subgénero, ánimo o etiquetas en común")

    spectral_score = _score_spectral(left, right)
    if spectral_score is not None:
        component_scores["spectral"] = spectral_score
        explanations.append(f"Spectral similarity is {spectral_score:.2f}")

    spectral_edge_score = _score_spectral_edge(left, right)
    if spectral_edge_score is not None:
        component_scores["spectral_edge"] = spectral_edge_score
        explanations.append(f"Edge spectral similarity (out→in) is {spectral_edge_score:.2f}")

    tonal_score = _score_tonal(left, right)
    if tonal_score is not None:
        component_scores["tonal"] = tonal_score
        explanations.append(f"Tonal compatibility is {tonal_score:.2f}")

    danceability_score = _score_danceability(left, right)
    if danceability_score is not None:
        component_scores["danceability"] = danceability_score
        explanations.append(f"Danceability similarity is {danceability_score:.2f}")

    triad_score = _score_triad(left, right)
    if triad_score is not None:
        component_scores["triad"] = triad_score[0]
        explanations.append(f"Tríada/tanda ensayada compartida: {'/'.join(sorted(triad_score[1]))}")

    spectral_penalty = _spectral_color_penalty(left, right, scoring_config.spectral_cohesion)
    if spectral_penalty:
        warnings.append(
            f"Penalización de color espectral aplicada: {spectral_penalty:.2f} "
            f"({left.spectral_profile.dominant_color} → {right.spectral_profile.dominant_color})"
        )

    total_score = _weighted_total(component_scores, effective_weights)
    compatibility_score = _axis_total(component_scores, effective_weights, COMPATIBILITY_COMPONENTS)
    mixability_score = _axis_total(component_scores, effective_weights, MIXABILITY_COMPONENTS)
    # Spectral color is a whole-transition penalty, not part of either informative axis.
    total_score = max(0.0, min(1.0, total_score - spectral_penalty))
    return _store(
        TransitionScore(
            left_path=left.path,
            right_path=right.path,
            total_score=round(total_score, 6),
            compatibility_score=None if compatibility_score is None else round(compatibility_score, 6),
            mixability_score=None if mixability_score is None else round(mixability_score, 6),
            component_scores=component_scores,
            explanations=explanations,
            warnings=warnings,
        )
    )


def _metadata_warnings(left: TrackRecord, right: TrackRecord, required_fields: tuple[str, ...]) -> list[str]:
    warnings: list[str] = []
    for label, track in (("pista izquierda", left), ("pista derecha", right)):
        missing = [field for field in required_fields if getattr(track, field) is None]
        if missing:
            warnings.append(f"{label} sin metadatos obligatorios: {', '.join(missing)}")
        if track.bpm is not None and not is_valid_bpm(track.bpm):
            warnings.append(f"{label} tiene un BPM inválido: se espera un tempo positivo finito")
    return warnings


def _invalid_camelot_warnings(left: TrackRecord, right: TrackRecord) -> list[str]:
    warnings: list[str] = []
    for label, track in (("pista izquierda", left), ("pista derecha", right)):
        if track.camelot_key is not None:
            try:
                score_camelot_transition(track.camelot_key, track.camelot_key)
            except ValueError:
                warnings.append(f"{label} tiene una tonalidad Camelot inválida: {track.camelot_key}")
    return warnings or ["invalid Camelot key"]


# 2% per side of the 2:1 ratio, accounts for BPM detection measurement noise. Compared
# below as `HALF_TIME_RATIO_TOLERANCE * 2.0` because the check is against the ratio
# (which spans 2.0 +/- tolerance on each side), giving an effective band of [1.96, 2.04].
HALF_TIME_RATIO_TOLERANCE = 0.02

# Percentage points subtracted from the BPM difference before the BPM component
# is scored, when either track has a variable tempo (several Serato grid
# markers). 2 points turns the 3 % adjacency budget into an effective 5 %, the
# DJ-study tolerance the research suggests. Fixed-tempo pairs use 0.
VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT = 2.0

# Multiplier on the harmonic component when either track's stored key is
# «dudosa» (audio/key_estimate.py: it equals neither essentia estimate). Three
# quarters, because Mixed In Key matched both detectors on only 76.4 % of tracks
# where they agreed (and its maker reports 77 % on GiantSteps+): about one key in
# four is in question, and nobody knows which detector is right, so the pair keeps
# most of its credit, is never rejected, and the DJ gets a warning to listen.
KEY_DOUBT_HARMONIC_FACTOR = 0.75


def normalized_bpm_pair(left_bpm: float, right_bpm: float) -> tuple[float, float]:
    """Return a BPM pair with a half-time/double-time side folded down."""
    if not is_valid_bpm(left_bpm) or not is_valid_bpm(right_bpm):
        return left_bpm, right_bpm
    ratio = max(left_bpm, right_bpm) / min(left_bpm, right_bpm)
    if abs(ratio - 2.0) > HALF_TIME_RATIO_TOLERANCE * 2.0:
        return left_bpm, right_bpm
    if left_bpm > right_bpm:
        return left_bpm / 2.0, right_bpm
    return left_bpm, right_bpm / 2.0


def bpm_difference_percent(left_bpm: float, right_bpm: float) -> float:
    """Return the symmetric BPM difference after half-time normalization."""
    if not is_valid_bpm(left_bpm) or not is_valid_bpm(right_bpm):
        return 100.0
    left_bpm, right_bpm = normalized_bpm_pair(left_bpm, right_bpm)
    lower = min(left_bpm, right_bpm)
    upper = max(left_bpm, right_bpm)
    if lower <= 0:
        return 100.0
    return abs(upper - lower) / lower * 100


_bpm_difference_percent = bpm_difference_percent


def variable_tempo_bpm_allowance(left: TrackRecord, right: TrackRecord) -> float:
    """BPM points forgiven for a pair: the allowance when either track has a variable tempo, else 0."""
    return VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT if left.tempo_variable or right.tempo_variable else 0.0


def bpm_gate_difference_percent(left: TrackRecord, right: TrackRecord) -> float:
    """BPM difference every adjacency gate compares with its ceiling.

    The folded ``bpm_difference_percent`` minus ``variable_tempo_bpm_allowance``,
    floored at 0: the same allowance the BPM score uses, so scoring and the
    generation gates cannot drift apart. For fixed-tempo pairs it is exactly
    ``bpm_difference_percent``.
    """
    delta = bpm_difference_percent(left.bpm or 0.0, right.bpm or 0.0)
    allowance = variable_tempo_bpm_allowance(left, right)
    return max(0.0, delta - allowance) if allowance else delta


def _shifted_key(camelot_key: str, semitones: int) -> str:
    return shift_camelot_key(camelot_key, semitones)


def _key_shift_explanations(
    left_original: str,
    right_original: str,
    left_effective: str,
    right_effective: str,
    key_shift: KeyShiftConfig,
) -> list[str]:
    explanations: list[str] = []
    if key_shift.left_semitones:
        explanations.append(f"Pitch/key normalization shifted left key from {left_original} to {left_effective}")
    if key_shift.right_semitones:
        explanations.append(f"Pitch/key normalization shifted right key from {right_original} to {right_effective}")
    return explanations


def _score_bpm(left_bpm: float, right_bpm: float, config: TransitionScoringConfig, *, allowance: float = 0.0) -> float:
    delta = bpm_difference_percent(left_bpm, right_bpm)
    if allowance:
        delta = max(0.0, delta - allowance)
    if config.score_curve == "fuzzy":
        return _score_fuzzy(delta, config.bpm_thresholds)
    return _score_threshold(delta, config.bpm_thresholds)


def effective_energy_delta(left: TrackRecord, right: TrackRecord) -> tuple[float, bool]:
    """Compare energy_out(A) to energy_in(B), falling back to track energy levels."""
    if left.energy_out is not None and right.energy_in is not None:
        # A transition joins the outgoing section to the incoming section; the
        # whole-track scalar is only a fallback when either boundary is absent.
        return float(abs(left.energy_out - right.energy_in)), True
    return float(abs((left.energy_level or 0) - (right.energy_level or 0))), False


_effective_energy_delta = effective_energy_delta


def _score_energy(delta: float, config: TransitionScoringConfig) -> float:
    if config.score_curve == "fuzzy":
        return _score_fuzzy(delta, config.energy_thresholds)
    return _score_threshold(delta, config.energy_thresholds)


def _score_fuzzy(delta: float, thresholds: tuple[ThresholdScore, ...]) -> float:
    max_delta = max((threshold.max_delta for threshold in thresholds), default=0.0)
    if max_delta <= 0:
        return 0.0
    normalized = min(max(delta / max_delta, 0.0), 1.0)
    return round(1.0 - normalized**2, 6)


def _score_threshold(delta: float, thresholds: tuple[ThresholdScore, ...]) -> float:
    for threshold in sorted(thresholds, key=lambda candidate: candidate.max_delta):
        if delta <= threshold.max_delta:
            return threshold.score
    return 0.0


def _score_tags(left: TrackRecord, right: TrackRecord) -> tuple[float, int, int] | None:
    left_tags = _normalized_tags(left)
    right_tags = _normalized_tags(right)
    union = left_tags | right_tags
    if not union:
        return None
    overlap = left_tags & right_tags
    return len(overlap) / len(union), len(overlap), len(union)


def _normalized_tags(track: TrackRecord) -> set[str]:
    values = [*track.tags]
    if track.genre:
        values.append(track.genre)
    return {value.strip().casefold() for value in values if value.strip()}


def _score_spectral(left: TrackRecord, right: TrackRecord) -> float | None:
    if left.spectral_profile is None or right.spectral_profile is None:
        return None
    return score_spectral_similarity(left.spectral_profile, right.spectral_profile)


def _score_spectral_edge(left: TrackRecord, right: TrackRecord) -> float | None:
    if left.edge_spectral_profile is None or right.edge_spectral_profile is None:
        return None
    return score_spectral_similarity(left.edge_spectral_profile.outro, right.edge_spectral_profile.intro)


def _score_tonal(left: TrackRecord, right: TrackRecord) -> float | None:
    """Return the TIV cosine similarity, or None when either profile is absent/degenerate."""
    return tiv_compatibility(left.tonal_profile, right.tonal_profile)


def _score_danceability(left: TrackRecord, right: TrackRecord) -> float | None:
    if left.danceability_profile is None or right.danceability_profile is None:
        return None
    score = 1.0 - abs(left.danceability_profile.score - right.danceability_profile.score)
    return min(max(score, 0.0), 1.0)


def _score_triad(left: TrackRecord, right: TrackRecord) -> tuple[float, frozenset[str]] | None:
    """Return the rehearsed-cluster overlap, or None when there is no evidence.

    A shared identity is the rehearsed-together contract: those two tracks have
    been played as a junction before, so the component scores 1.0. Everything
    else is ABSENT evidence rather than bad evidence -- a track outside any
    triad and a track in a different triad both leave this pair unrehearsed, so
    the component is omitted and scores neutral (0.5) like any other
    unevaluable component. Scoring disjoint identities as 0.0 would turn the
    bonus into a penalty on every ordinary pair, which is a gate wearing a
    bonus's weight.
    """
    shared = track_triad_identities(left) & track_triad_identities(right)
    return (1.0, shared) if shared else None


def _effective_weights(weights: ScoringWeights | None, config: TransitionScoringConfig) -> ScoringWeights:
    """Return weights with spectral weight scaled by spectral cohesion."""
    base = config.weights if weights is None else weights
    return base.model_copy(update={"spectral": base.spectral * (1.0 + config.spectral_cohesion)})


def _spectral_color_penalty(left: TrackRecord, right: TrackRecord, cohesion: float) -> float:
    """Penalty when adjacent tracks have different dominant spectral colors."""
    if cohesion <= 0:
        return 0.0
    left_profile = left.spectral_profile
    right_profile = right.spectral_profile
    if left_profile is None or right_profile is None:
        return 0.0
    if left_profile.dominant_color == right_profile.dominant_color:
        return 0.0
    return cohesion * 0.25


def _weighted_total(component_scores: dict[str, float], weights: ScoringWeights) -> float:
    """Combine component scores, scoring unevaluable components as neutral.

    Dropping absent components from the denominator instead used to inflate the
    total, so a pair with no tags and no spectral profile scored a perfect 1.0
    while a fully-described but clashing pair scored 0.83. The optimizer maximizes
    adjacent scores, so it systematically preferred the least documented tracks --
    worst during the progressive spectral pass, when much of the library has no
    profile yet. Neutral keeps the ordering honest: clash < unknown < match.
    """
    all_weights = {name: getattr(weights, name) for name in SCORED_COMPONENTS}
    total_weight = sum(all_weights.values())
    if total_weight <= 0:
        return 0.0
    return (
        sum(component_scores.get(name, NEUTRAL_COMPONENT_SCORE) * weight for name, weight in all_weights.items())
        / total_weight
    )


def _axis_total(component_scores: dict[str, float], weights: ScoringWeights, names: tuple[str, ...]) -> float | None:
    """Combine one informative axis, treating unevaluable components as neutral."""
    axis_weights = {name: getattr(weights, name) for name in names}
    total_weight = sum(axis_weights.values())
    if total_weight <= 0:
        return None
    return (
        sum(component_scores.get(name, NEUTRAL_COMPONENT_SCORE) * weight for name, weight in axis_weights.items())
        / total_weight
    )
