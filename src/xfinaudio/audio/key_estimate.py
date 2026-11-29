"""Second-opinion key estimate with essentia ``KeyExtractor`` and the «Tonalidad dudosa» rule.

XfinAudio copies its key from Mixed In Key. This module listens to the audio on its
own (read-only decode, whole file, 44.1 kHz mono) and estimates the key twice, with
the ``edma`` and ``bgate`` profiles, exactly as the 2026-11-28 research did
(``evidencia/investigacion-mejora/tono-bpm/estimate_key.py``). The estimate never
replaces the stored key; it only flags it.

Rule (``key_is_doubtful``): a stored key is doubtful when it equals neither the
``edma`` nor the ``bgate`` estimate. A track that was not analysed, or has no stored
key, is never doubtful. Evidence: on 400 tracks, when ``edma`` and ``bgate`` agree
with each other Mixed In Key matches them on only 76.4 % (246/322), so disagreeing
with both detectors is the clearest available sign the key needs a listen.
"""

from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

LOGGER = logging.getLogger(__name__)

CURRENT_KEY_ESTIMATE_VERSION = 1
KEY_PROFILES = ("edma", "bgate")
SAMPLE_RATE = 44100

# Camelot <-> pitch class (0 = C), copied from the research. Minor = A ring, major = B ring.
_MINOR_PC_TO_CAMELOT = {8: 1, 3: 2, 10: 3, 5: 4, 0: 5, 7: 6, 2: 7, 9: 8, 4: 9, 11: 10, 6: 11, 1: 12}
_MAJOR_PC_TO_CAMELOT = {11: 1, 6: 2, 1: 3, 8: 4, 3: 5, 10: 6, 5: 7, 0: 8, 7: 9, 2: 10, 9: 11, 4: 12}
_NOTE_PC = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6,
    "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11,
}  # fmt: skip


class KeyGuess(BaseModel):
    """One profile's estimate: the Camelot code and essentia's key strength."""

    model_config = ConfigDict(frozen=True)

    camelot: str = Field(pattern=r"^(1[0-2]|[1-9])[AB]$")
    strength: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)


class KeyEstimate(BaseModel):
    """Both estimates for one file, plus the analyser that made them and the file identity."""

    model_config = ConfigDict(frozen=True)

    edma: KeyGuess
    bgate: KeyGuess
    analyzer: str = "essentia 2.1-beta6-dev KeyExtractor"
    analysis_version: int = Field(default=CURRENT_KEY_ESTIMATE_VERSION, ge=1)
    # The file identity the estimate was made from; the repository stamps it on save.
    source_mtime_ns: int | None = None
    source_size_bytes: int | None = None


def essentia_to_camelot(key: str, scale: str) -> str:
    """Map an essentia ``(key, scale)`` pair such as ``("A", "minor")`` to Camelot (``8A``)."""
    pitch_class = _NOTE_PC[key.strip().upper()]
    if scale.strip().lower() == "minor":
        return f"{_MINOR_PC_TO_CAMELOT[pitch_class]}A"
    return f"{_MAJOR_PC_TO_CAMELOT[pitch_class]}B"


def _essentia() -> tuple[Any, Any]:
    essentia = importlib.import_module("essentia")
    standard = importlib.import_module("essentia.standard")
    essentia.log.warningActive = False
    essentia.log.infoActive = False
    return essentia, standard


def analyze_key_estimate(path: Path | str) -> KeyEstimate | None:
    """Estimate the key of ``path`` with both profiles; ``None`` when it cannot be decoded.

    The file is only read. About 1.06 s per track was measured (0.95 s decoding).
    """
    if not Path(path).is_file():
        return None
    try:
        essentia, standard = _essentia()
        audio = standard.MonoLoader(filename=str(path), sampleRate=SAMPLE_RATE)()
        if len(audio) == 0:
            return None
        guesses = {}
        for profile in KEY_PROFILES:
            key, scale, strength = standard.KeyExtractor(profileType=profile, sampleRate=SAMPLE_RATE)(audio)
            guesses[profile] = KeyGuess(
                camelot=essentia_to_camelot(key, scale), strength=round(min(1.0, max(0.0, float(strength))), 4)
            )
        return KeyEstimate(
            edma=guesses["edma"], bgate=guesses["bgate"], analyzer=f"essentia {essentia.__version__} KeyExtractor"
        )
    except Exception:
        LOGGER.exception("Key estimate failed")
        return None


def _normalized(key: str | None) -> str:
    return (key or "").strip().upper()


def key_is_doubtful(camelot_key: str | None, estimate: KeyEstimate | None) -> bool:
    """The single «Tonalidad dudosa» rule: the stored key equals neither estimate."""
    stored = _normalized(camelot_key)
    if estimate is None or not stored:
        return False
    return stored not in {estimate.edma.camelot, estimate.bgate.camelot}


def key_doubt_alternatives(camelot_key: str | None, estimate: KeyEstimate | None) -> tuple[str, ...]:
    """The other detector's keys to show for a doubtful key: ``edma`` first, ``bgate`` when it differs."""
    if estimate is None or not key_is_doubtful(camelot_key, estimate):
        return ()
    edma, bgate = estimate.edma.camelot, estimate.bgate.camelot
    return (edma,) if edma == bgate else (edma, bgate)


def key_doubt_text(alternatives: tuple[str, ...]) -> str:
    """Plain Spanish: «otro detector dice 9A» or «otros detectores dicen 9A y 10B»."""
    if len(alternatives) == 1:
        return f"otro detector dice {alternatives[0]}"
    return f"otros detectores dicen {' y '.join(alternatives)}"


__all__ = [
    "CURRENT_KEY_ESTIMATE_VERSION",
    "KEY_PROFILES",
    "KeyEstimate",
    "KeyGuess",
    "analyze_key_estimate",
    "essentia_to_camelot",
    "key_doubt_alternatives",
    "key_doubt_text",
    "key_is_doubtful",
]
