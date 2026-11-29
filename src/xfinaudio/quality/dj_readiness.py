"""DJ readiness checks for playlist and Serato export confidence."""

from __future__ import annotations

import csv
import json
import logging
import math
from collections.abc import Iterable
from io import StringIO
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from xfinaudio.audio.key_estimate import key_doubt_alternatives, key_doubt_text
from xfinaudio.exporting.csv_safety import spreadsheet_safe_text
from xfinaudio.exporting.serato_crate import SeratoExportPlan, validate_serato_crate_file
from xfinaudio.library.models import TrackRecord
from xfinaudio.metadata.tempo import is_valid_bpm
from xfinaudio.quality.duplicate_tracks import find_duplicate_groups, format_duplicate_detail
from xfinaudio.quality.recommendation_quality import RecommendationQualityReport
from xfinaudio.recommendation.camelot import score_camelot_transition
from xfinaudio.recommendation.playlist_service import MAX_ADJACENT_BPM_DIFFERENCE_PERCENT, PlaylistRecommendation
from xfinaudio.recommendation.scoring import bpm_difference_percent, effective_energy_delta

LOGGER = logging.getLogger(__name__)

ReadinessStatus = Literal["ready", "needs_review", "blocked"]
_STATUS_LABELS: dict[ReadinessStatus, str] = {
    "ready": "Listo",
    "needs_review": "Revisión recomendada",
    "blocked": "Bloqueado",
}
_STATUS_RANK: dict[ReadinessStatus, int] = {"ready": 0, "needs_review": 1, "blocked": 2}

# Largest adjacent energy step (1-10 scale) a set can take without jarring the
# floor. Mixed In Key's guidance is to mix "the same Energy Level or songs that
# are only one number apart", so the line sits at 1 rather than at the 3 the
# internal scoring curve suggested. Measured across 12 real sets, 97% of
# transitions already move 0 or 1, so this flags the 4% that jump without
# drowning the report in noise -- at 3 the check fired on 1 of 265 transitions.
MAX_ADJACENT_ENERGY_JUMP = 1

# Track-length mix (T8/S12). The cycle test put 1.8-2.8 min DJ edits next to
# 6-9 min extended mixes: a short edit under 3:00 breaks the pacing of a set
# whose median track runs over 5:00. Radio edits (3-4 min) and an all-edits set
# stay quiet. Advisory only: needs_review, never blocked.
SHORT_TRACK_MAX_SECONDS = 180.0
LONG_SET_MEDIAN_MIN_SECONDS = 300.0
_MAX_NAMED_SHORT_TRACKS = 5

# Very long tracks (T10): an 18:09 medley sat in a set whose median ran ~5-6 min
# and no check named it. 12:00 is twice the typical 6-minute extended mix, so
# extended and club mixes (5-10 min) stay quiet; a set made of long mixes (median
# over 12:00) stays quiet too, mirroring the all-edits rule above.
LONG_TRACK_MIN_SECONDS = 720.0

# Overall BPM drift (T10): a list walked from 115.7 to 149.8 BPM (29 %) with
# every neighbour step under 5 %, so the adjacent check never saw it. 15 % is
# about one genre band (house 120-128, techno 125-140 spans ~12 %): a deliberate
# ramp inside a genre stays quiet, a drift into another genre's tempo is named.
MAX_SET_BPM_DRIFT_PERCENT = 15.0

# A clash is a neighbour pair whose keys score 0 under ``score_camelot_transition``.
_MAX_NAMED_KEY_CLASHES = 5

KEY_CLASH_LABEL = "Compatibilidad armónica"
BPM_DRIFT_LABEL = "Rango de BPM"
LONG_TRACK_LABEL = "Pistas muy largas"
TRACK_LENGTH_LABEL = "Duración de las pistas"
TRANSITION_WARNINGS_LABEL = "Avisos de transición"

# Advisory checks (T8/T10) describe the shape of a set, not a fault: they only ever
# need review, never block, and never refuse Live guidance (see ``is_live_ready``).
ADVISORY_CHECK_LABELS: frozenset[str] = frozenset(
    {KEY_CLASH_LABEL, BPM_DRIFT_LABEL, LONG_TRACK_LABEL, TRACK_LENGTH_LABEL}
)


class DjReadinessCheck(BaseModel):
    """One operational readiness signal for a DJ playlist."""

    model_config = ConfigDict(frozen=True)

    label: str
    status: ReadinessStatus
    detail: str


class DjReadinessReport(BaseModel):
    """Aggregated readiness result for taking a playlist into Serato or performance prep."""

    model_config = ConfigDict(frozen=True)

    status: ReadinessStatus
    summary: str
    checks: list[DjReadinessCheck]
    blocker_count: int
    review_count: int


def is_live_ready(report: DjReadinessReport) -> bool:
    """Whether Live guidance may use this set: every check is ready, except advisory ones needing review."""
    return all(
        check.status == "ready" or (check.status == "needs_review" and check.label in ADVISORY_CHECK_LABELS)
        for check in report.checks
    )


def headline_review_count(recommendation: PlaylistRecommendation, report: DjReadinessReport) -> int:
    """The readiness checks a review headline adds to its warnings, each warning counted once.

    The headline already counts every list-level warning («Cambios espectrales», …) one by
    one. «Avisos de transición» also counts those, so it adds one only when it covers
    something more: a warning on at least one transition.
    """
    transition_only = any(score.warnings for score in recommendation.transition_scores)
    return sum(
        1
        for check in report.checks
        if check.status == "needs_review" and (check.label != TRANSITION_WARNINGS_LABEL or transition_only)
    )


def build_dj_readiness_report(
    recommendation: PlaylistRecommendation,
    quality_report: RecommendationQualityReport,
    *,
    serato_plan: SeratoExportPlan | None = None,
    serato_volume_root: Path | None = None,
    min_average_transition_score: float = 0.65,
) -> DjReadinessReport:
    """Build an operational readiness report from recommendation quality and optional Serato state."""
    checks = [
        _playlist_size_check(recommendation),
        _metadata_check(recommendation),
        _duplicate_tracks_check(recommendation),
        _bpm_continuity_check(recommendation),
        _bpm_drift_check(recommendation),
        _key_clash_check(recommendation),
        _energy_continuity_check(recommendation),
        _track_length_check(recommendation),
        _long_track_check(recommendation),
        _transition_warning_check(recommendation),
        _average_score_check(quality_report, min_average_transition_score),
    ]
    if serato_plan is not None:
        checks.append(validate_serato_round_trip(serato_plan, volume_root=serato_volume_root))

    status = _worst_status(check.status for check in checks)
    blocker_count = sum(1 for check in checks if check.status == "blocked")
    review_count = sum(1 for check in checks if check.status == "needs_review")
    if blocker_count:
        LOGGER.warning(
            "DJ readiness: %d blocker(s) in %d-track playlist", blocker_count, len(recommendation.ordered_tracks)
        )
    elif review_count:
        LOGGER.info(
            "DJ readiness: %d item(s) need review in %d-track playlist",
            review_count,
            len(recommendation.ordered_tracks),
        )
    max_bpm_jump = _max_bpm_jump_percent(recommendation)
    summary = (
        f"{_STATUS_LABELS[status]} — "
        f"{blocker_count} bloqueo(s), {review_count} aviso(s); "
        f"salto máx. de BPM {max_bpm_jump:.2f}%"
    )
    return DjReadinessReport(
        status=status,
        summary=summary,
        checks=checks,
        blocker_count=blocker_count,
        review_count=review_count,
    )


def export_dj_readiness_json(report: DjReadinessReport) -> str:
    """Return a deterministic JSON export for a DJ readiness report."""
    return json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def export_dj_readiness_csv(report: DjReadinessReport) -> str:
    """Return a CSV export with stable DJ readiness check columns."""
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=["check", "status", "detail"], lineterminator="\n")
    writer.writeheader()
    for check in report.checks:
        writer.writerow(
            {
                "check": spreadsheet_safe_text(check.label),
                "status": check.status,
                "detail": spreadsheet_safe_text(check.detail),
            }
        )
    return output.getvalue()


def write_dj_readiness_report(
    report: DjReadinessReport, json_target: str | Path, csv_target: str | Path
) -> tuple[Path, Path]:
    """Write JSON and CSV DJ readiness reports to caller-provided targets."""
    json_path = Path(json_target)
    csv_path = Path(csv_target)
    json_path.write_text(export_dj_readiness_json(report), encoding="utf-8")
    csv_path.write_text(export_dj_readiness_csv(report), encoding="utf-8")
    return json_path, csv_path


def validate_serato_round_trip(plan: SeratoExportPlan, *, volume_root: Path | None = None) -> DjReadinessCheck:
    """Validate that a written Serato crate matches the plan and its track paths resolve on disk."""
    if not plan.target_path.exists():
        return DjReadinessCheck(
            label="Verificación Serato",
            status="blocked",
            detail=f"No se escribió el crate de Serato: {plan.target_path}",
        )
    if not validate_serato_crate_file(plan):
        return DjReadinessCheck(
            label="Verificación Serato",
            status="blocked",
            detail="Los bytes del crate de Serato no coinciden con la exportación planificada",
        )

    root = volume_root or plan.serato_root.parent
    unresolved = [relative_path for relative_path in plan.relative_paths if not (root / Path(relative_path)).exists()]
    if unresolved:
        track_word = "pista" if len(unresolved) == 1 else "pistas"
        return DjReadinessCheck(
            label="Verificación Serato",
            status="blocked",
            detail=f"{len(unresolved)} {track_word} sin resolver; Serato podría no cargar esos archivos",
        )

    return DjReadinessCheck(
        label="Verificación Serato",
        status="ready",
        detail=f"El crate de Serato valida y {len(plan.relative_paths)} pista(s) existen en disco",
    )


def format_dj_readiness_summary(report: DjReadinessReport) -> str:
    """Return a compact desktop label for a readiness report."""
    return f"Preparación DJ: {report.summary}"


def _playlist_size_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    track_count = len(recommendation.ordered_tracks)
    if track_count < 2:
        return DjReadinessCheck(
            label="Tamaño de la lista",
            status="blocked",
            detail="Se necesitan al menos 2 pistas para validar una transición de DJ",
        )
    return DjReadinessCheck(
        label="Tamaño de la lista",
        status="ready",
        detail=f"{track_count} pista(s) disponibles para revisión de transiciones",
    )


def _metadata_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    incomplete = [track for track in recommendation.ordered_tracks if track.metadata_status != "complete"]
    missing = [track for track in recommendation.ordered_tracks if track.missing_required_fields]
    absent_required_values = [
        track
        for track in recommendation.ordered_tracks
        if not is_valid_bpm(track.bpm) or track.camelot_key is None or track.energy_level is None
    ]
    if incomplete or missing or absent_required_values:
        affected_paths = {track.path for track in [*incomplete, *missing, *absent_required_values]}
        return DjReadinessCheck(
            label="Metadatos requeridos",
            status="blocked",
            detail=f"{len(affected_paths)} pista(s) necesita(n) metadatos de BPM, tonalidad o energía",
        )
    return DjReadinessCheck(
        label="Metadatos requeridos",
        status="ready",
        detail="Todas las pistas recomendadas tienen metadatos de BPM, tonalidad y energía",
    )


def _bpm_continuity_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    if any(not is_valid_bpm(track.bpm) for track in recommendation.ordered_tracks):
        return DjReadinessCheck(
            label="Continuidad de BPM",
            status="blocked",
            detail="Continuidad de BPM no disponible: corrige los metadatos de tempo ausentes o inválidos",
        )
    max_jump = _max_bpm_jump_percent(recommendation)
    if max_jump > MAX_ADJACENT_BPM_DIFFERENCE_PERCENT:
        return DjReadinessCheck(
            label="Continuidad de BPM",
            status="needs_review",
            detail=(
                f"Salto máximo entre BPM vecinos: {max_jump:.2f}%, "
                f"por encima del {MAX_ADJACENT_BPM_DIFFERENCE_PERCENT:.1f}% — "
                "exportación permitida, pero revisa la transición antes de tocar en directo"
            ),
        )
    return DjReadinessCheck(
        label="Continuidad de BPM",
        status="ready",
        detail=(
            f"Salto máximo entre BPM vecinos: {max_jump:.2f}%, dentro del {MAX_ADJACENT_BPM_DIFFERENCE_PERCENT:.1f}%"
        ),
    )


def _bpm_drift_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    """Flag a set whose slowest and fastest tempos sit far apart, even when every step is small."""
    bpms = [float(track.bpm or 0.0) for track in recommendation.ordered_tracks if is_valid_bpm(track.bpm)]
    if len(bpms) < 2:
        return DjReadinessCheck(
            label=BPM_DRIFT_LABEL, status="ready", detail="Rango de BPM no disponible: hacen falta 2 tempos válidos"
        )
    # Half, double and quarter tempos fold onto the octave nearest the set's median tempo.
    reference = sorted(bpms)[len(bpms) // 2]
    folded = [_nearest_octave(bpm, reference) for bpm in bpms]
    lowest, highest = min(folded), max(folded)
    # Multiply before dividing so a 100 → 115 walk reads exactly 15 %, not 15.000000000000002.
    drift = (highest - lowest) * 100 / lowest
    span = (
        f"{_above_threshold_text(drift, MAX_SET_BPM_DRIFT_PERCENT)} % a lo largo del set "
        f"({_bpm_range_text(lowest, highest, drift > MAX_SET_BPM_DRIFT_PERCENT)})"
    )
    if drift > MAX_SET_BPM_DRIFT_PERCENT:
        return DjReadinessCheck(
            label=BPM_DRIFT_LABEL,
            status="needs_review",
            detail=(
                f"El BPM se aleja {span}, por encima del {MAX_SET_BPM_DRIFT_PERCENT:.0f} % — "
                "exportación permitida; revisa si quieres ese cambio de tempo"
            ),
        )
    return DjReadinessCheck(
        label=BPM_DRIFT_LABEL,
        status="ready",
        detail=f"El BPM varía {span}, dentro del {MAX_SET_BPM_DRIFT_PERCENT:.0f} %",
    )


def _nearest_octave(bpm: float, reference: float) -> float:
    """``bpm`` times 2^k, k in -2..2, whichever lies closest (in ratio) to ``reference``."""
    return min((bpm * 2.0**k for k in range(-2, 3)), key=lambda candidate: abs(math.log(candidate / reference)))


def _bpm_range_text(lowest: float, highest: float, above: bool) -> str:
    """«de a a b» with a decimal comma and the fewest decimals (1-6) whose own drift reads on the
    same side of the threshold as the real one, so the range never contradicts the percentage."""
    for decimals in range(1, 7):
        low, high = round(lowest, decimals), round(highest, decimals)
        if low > 0 and ((high - low) * 100 / low > MAX_SET_BPM_DRIFT_PERCENT) == above:
            return f"de {_decimal_text(lowest, decimals)} a {_decimal_text(highest, decimals)}"
    # Past the precision limit only a drift above the threshold can still hide (a drift at or
    # under it reads exactly on the limit, which agrees): say the top is above its rounded value.
    top = math.floor(highest * 10) / 10
    return f"de {_decimal_text(lowest, 1)} a más de {_decimal_text(top, 1)}"


def _decimal_text(value: float, decimals: int) -> str:
    return f"{value:.{decimals}f}".replace(".", ",")


def _above_threshold_text(value: float, threshold: float) -> str:
    """«un ``value``» with the fewest decimals (0-6) that still read on its own side of ``threshold``;
    past that precision limit, «más del ``threshold``» so the text never contradicts the status."""
    for decimals in range(7):
        rounded = round(value, decimals)
        if (value > threshold) == (rounded > threshold):
            return f"un {_decimal_text(value, decimals)}"
    return f"más del {_decimal_text(threshold, 0)}"


def _key_label(track: TrackRecord) -> str:
    key = track.camelot_key or ""
    alternatives = key_doubt_alternatives(track.camelot_key, track.key_estimate)
    doubt = f", dudosa: {key_doubt_text(alternatives)}" if alternatives else ""
    return f"{_track_name(track)} ({key}{doubt})"


def _key_clash_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    """Name neighbour pairs whose stored keys do not combine under the Camelot rule."""
    clashes: list[tuple[TrackRecord, TrackRecord]] = []
    tracks = recommendation.ordered_tracks
    for left, right in zip(tracks, tracks[1:], strict=False):
        try:
            if score_camelot_transition(left.camelot_key or "", right.camelot_key or "") == 0.0:
                clashes.append((left, right))
        except ValueError:
            continue  # a missing or invalid key is the metadata check's to report
    if not clashes:
        return DjReadinessCheck(
            label=KEY_CLASH_LABEL,
            status="ready",
            detail="Todas las transiciones tienen tonalidades que combinan",
        )
    count = len(clashes)
    noun = "transición" if count == 1 else "transiciones"
    joined = _join_names(
        [f"{_key_label(left)} → {_key_label(right)}" for left, right in clashes], _MAX_NAMED_KEY_CLASHES
    )
    doubtful = sum(
        1 for pair in clashes if any(key_doubt_alternatives(track.camelot_key, track.key_estimate) for track in pair)
    )
    doubt_note = ""
    if doubtful:
        verb = "combine" if doubtful == 1 else "combinen"
        doubt_note = f"{doubtful} con tonalidad dudosa, puede que sí {verb}; "
    return DjReadinessCheck(
        label=KEY_CLASH_LABEL,
        status="needs_review",
        detail=(
            f"{count} {noun} con tonalidades que no combinan: {joined} — "
            f"{doubt_note}exportación permitida; revisa esas mezclas antes de tocar en directo"
        ),
    )


def _max_energy_jump(recommendation: PlaylistRecommendation) -> int:
    # Two answers to the same transition question are worse than either one.
    return max(
        (
            int(effective_energy_delta(left, right)[0])
            for left, right in zip(recommendation.ordered_tracks, recommendation.ordered_tracks[1:], strict=False)
            if left.energy_level is not None and right.energy_level is not None
        ),
        default=0,
    )


def _energy_continuity_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    """Flag abrupt energy changes between adjacent tracks.

    The average transition score does not surface these: energy weighs 0.15
    under harmonic_journey, so an eight-level jump stays buried under a perfect
    harmonic and BPM match while the floor empties.
    """
    max_jump = _max_energy_jump(recommendation)
    if max_jump > MAX_ADJACENT_ENERGY_JUMP:
        return DjReadinessCheck(
            label="Continuidad de energía",
            status="needs_review",
            detail=(
                f"Salto máximo de energía entre pistas vecinas: {max_jump} niveles, "
                f"por encima de {MAX_ADJACENT_ENERGY_JUMP} — "
                "exportación permitida, pero revisa la transición antes de tocar en directo"
            ),
        )
    return DjReadinessCheck(
        label="Continuidad de energía",
        status="ready",
        detail=(
            f"Salto máximo de energía entre pistas vecinas: {max_jump} niveles, dentro de {MAX_ADJACENT_ENERGY_JUMP}"
        ),
    )


def _minutes(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def _minutes_above(seconds: float, threshold: float) -> str:
    """m:ss, plus tenths (or finer) of a second when whole seconds would not read above ``threshold``;
    «más de m:ss» when even six decimals would not."""
    if int(seconds) > threshold:
        return _minutes(seconds)
    for decimals in range(1, 7):
        rounded = round(seconds, decimals)
        if rounded > threshold:
            return f"{_minutes(rounded)},{f'{rounded:.{decimals}f}'.split('.')[1]}"
    # Past the precision limit the length still reads on the threshold: say it is above it.
    return f"más de {_minutes(threshold)}"


def _track_name(track: TrackRecord) -> str:
    return track.title or Path(track.path).stem


def _join_names(names: list[str], limit: int) -> str:
    """«a, b y c», showing at most ``limit`` names and then «N más»."""
    if len(names) > limit:
        names = [*names[:limit], f"{len(names) - limit} más"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} y {names[-1]}"


def _known_durations(recommendation: PlaylistRecommendation) -> tuple[list[TrackRecord], float]:
    """One entry per file with a known duration, and the median of those durations."""
    # One entry per file: a repeated track counts once, for the median and for the names.
    seen: set[str] = set()
    known: list[TrackRecord] = []
    for track in recommendation.ordered_tracks:
        if track.path not in seen and track.duration is not None and track.duration > 0:
            known.append(track)
        seen.add(track.path)
    durations = sorted(float(track.duration or 0.0) for track in known)
    middle = len(durations) // 2
    median = (
        0.0
        if not durations
        else durations[middle]
        if len(durations) % 2
        else (durations[middle - 1] + durations[middle]) / 2
    )
    return known, median


def _track_length_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    """Flag short edits inside a set of long tracks, naming each short track once (T4 per-track counting)."""
    known, median = _known_durations(recommendation)
    short: list[TrackRecord] = []
    if median > LONG_SET_MEDIAN_MIN_SECONDS:
        short = [track for track in known if float(track.duration or 0.0) < SHORT_TRACK_MAX_SECONDS]
    if not short:
        return DjReadinessCheck(
            label=TRACK_LENGTH_LABEL,
            status="ready",
            detail="Duraciones parecidas: no hay versiones cortas en un set de pistas largas",
        )
    joined = _join_names(
        [f"{_track_name(track)} {_minutes(float(track.duration or 0.0))}" for track in short], _MAX_NAMED_SHORT_TRACKS
    )
    count = len(short)
    versions, swap = ("versión corta", "cámbiala") if count == 1 else ("versiones cortas", "cámbialas")
    return DjReadinessCheck(
        label=TRACK_LENGTH_LABEL,
        status="needs_review",
        detail=(
            f"Hay {count} {versions} (menos de {_minutes(SHORT_TRACK_MAX_SECONDS)}) en un set de pistas largas: "
            f"{joined} — exportación permitida; {swap} por la versión extendida si quieres duraciones parecidas"
        ),
    )


def _long_track_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    """Flag very long tracks (a medley, a full mix) inside a set of shorter tracks, each named once."""
    known, median = _known_durations(recommendation)
    long: list[TrackRecord] = []
    if median <= LONG_TRACK_MIN_SECONDS:
        long = [track for track in known if float(track.duration or 0.0) > LONG_TRACK_MIN_SECONDS]
    if not long:
        return DjReadinessCheck(
            label=LONG_TRACK_LABEL,
            status="ready",
            detail="Duraciones parecidas: no hay pistas muy largas en un set de pistas más cortas",
        )
    joined = _join_names(
        [
            f"{_track_name(track)} {_minutes_above(float(track.duration or 0.0), LONG_TRACK_MIN_SECONDS)}"
            for track in long
        ],
        _MAX_NAMED_SHORT_TRACKS,
    )
    count = len(long)
    tracks, swap = ("pista muy larga", "cámbiala") if count == 1 else ("pistas muy largas", "cámbialas")
    return DjReadinessCheck(
        label=LONG_TRACK_LABEL,
        status="needs_review",
        detail=(
            f"Hay {count} {tracks} (más de {_minutes(LONG_TRACK_MIN_SECONDS)}) en un set de pistas más cortas: "
            f"{joined} — exportación permitida; {swap} por una versión más corta si quieres duraciones parecidas"
        ),
    )


# Per-pair warnings that describe one track, not the transition: the scorer emits
# them once per side, so a track in the middle of a list shows up twice. They are
# counted once per track path (T4/S5). Prefix -> wording for the breakdown.
_PER_TRACK_WARNING_KINDS: tuple[tuple[str, str], ...] = (
    ("Tempo variable en la ", "con tempo variable"),
    ("Tonalidad dudosa en la ", "con tonalidad dudosa"),
)


def _per_track_warning_path(warning: str, prefix: str, left_path: str, right_path: str) -> str | None:
    side = warning[len(prefix) :]
    if side.startswith("pista izquierda"):
        return left_path
    if side.startswith("pista derecha"):
        return right_path
    return None


def _transition_warning_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    transition_count = len(recommendation.warnings)
    tracks_by_kind: dict[str, set[str]] = {wording: set() for _, wording in _PER_TRACK_WARNING_KINDS}
    for score in recommendation.transition_scores:
        for warning in score.warnings:
            path = None
            for prefix, wording in _PER_TRACK_WARNING_KINDS:
                if warning.startswith(prefix):
                    path = _per_track_warning_path(warning, prefix, score.left_path, score.right_path)
                    if path is not None:
                        tracks_by_kind[wording].add(path)
                    break
            if path is None:
                transition_count += 1
    track_parts = [f"{len(paths)} pista(s) {wording}" for wording, paths in tracks_by_kind.items() if paths]
    if track_parts:
        parts = ([f"{transition_count} aviso(s) de transición"] if transition_count else []) + track_parts
        joined = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} y {parts[-1]}"
        return DjReadinessCheck(
            label=TRANSITION_WARNINGS_LABEL,
            status="needs_review",
            detail=f"{joined} requieren revisión del DJ antes de exportar",
        )
    if transition_count:
        return DjReadinessCheck(
            label=TRANSITION_WARNINGS_LABEL,
            status="needs_review",
            detail=f"{transition_count} aviso(s) requieren revisión del DJ antes de exportar",
        )
    return DjReadinessCheck(
        label=TRANSITION_WARNINGS_LABEL,
        status="ready",
        detail="Sin avisos de recomendación ni de transición",
    )


def _average_score_check(report: RecommendationQualityReport, minimum_score: float) -> DjReadinessCheck:
    if report.transition_count == 0:
        return DjReadinessCheck(
            label="Puntuación media de transición",
            status="blocked",
            detail="No hay transiciones disponibles para puntuar",
        )
    if report.average_transition_score < minimum_score:
        return DjReadinessCheck(
            label="Puntuación media de transición",
            status="needs_review",
            detail=f"La puntuación media {report.average_transition_score:.3f} está por debajo de {minimum_score:.2f}",
        )
    return DjReadinessCheck(
        label="Puntuación media de transición",
        status="ready",
        detail=f"La puntuación media {report.average_transition_score:.3f} está en o por encima de {minimum_score:.2f}",
    )


def _duplicate_tracks_check(recommendation: PlaylistRecommendation) -> DjReadinessCheck:
    """Advisory check: the same song or recording appearing twice in the session.

    Read-only and explainable; the DJ decides what to do, so the worst outcome
    is `needs_review` and export is never blocked.
    """
    groups = find_duplicate_groups(recommendation.ordered_tracks)
    if not groups:
        return DjReadinessCheck(label="Pistas repetidas", status="ready", detail="Sin pistas repetidas detectadas")
    LOGGER.warning(
        "DJ readiness: %d duplicate group(s) in %d-track playlist", len(groups), len(recommendation.ordered_tracks)
    )
    return DjReadinessCheck(
        label="Pistas repetidas",
        status="needs_review",
        detail=format_duplicate_detail(groups),
    )


def _max_bpm_jump_percent(recommendation: PlaylistRecommendation) -> float:
    return max(
        (
            bpm_difference_percent(left.bpm or 0.0, right.bpm or 0.0)
            for left, right in zip(recommendation.ordered_tracks, recommendation.ordered_tracks[1:], strict=False)
        ),
        default=0.0,
    )


def _worst_status(statuses: Iterable[ReadinessStatus]) -> ReadinessStatus:
    worst: ReadinessStatus = "ready"
    for status in statuses:
        if _STATUS_RANK[status] > _STATUS_RANK[worst]:
            worst = status
    return worst


__all__ = [
    "DjReadinessCheck",
    "DjReadinessReport",
    "ReadinessStatus",
    "build_dj_readiness_report",
    "export_dj_readiness_csv",
    "export_dj_readiness_json",
    "format_dj_readiness_summary",
    "validate_serato_round_trip",
    "write_dj_readiness_report",
]
