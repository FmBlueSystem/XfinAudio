"""Safe headless error, identity, and input helpers shared by command adapters."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from xfinaudio.audio.key_estimate import key_is_doubtful
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.playlist_service import known_release_year


class BackendError(Exception):
    """A safe-to-display command failure; never includes private filesystem paths."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _inside(path: Path, root: Path) -> bool:
    """Whether ``path`` is an existing, canonical file path under ``root``.

    The path is resolved once for both questions -- it stays under the root, and it is
    already canonical -- because resolving costs a filesystem walk per call and the answer
    is the same one (S15).
    """
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    return resolved.is_relative_to(root) and resolved == path


def _public_track(track: TrackRecord) -> dict[str, Any]:
    return {
        "id": hashlib.sha256(track.path.encode("utf-8")).hexdigest(),
        "title": track.title or Path(track.path).stem,
        "artist": track.artist or "",
        "bpm": track.bpm,
        # Serato's grid has more than one marker AND its segment-tempo spread exceeds
        # VARIABLE_TEMPO_SPREAD_PERCENT (2 %, metadata/serato_beatgrid.py): the BPM is not one number.
        "bpmVariable": track.tempo_variable,
        "key": track.camelot_key,
        # «Tonalidad dudosa»: the stored key equals neither essentia estimate (audio/key_estimate.py).
        "keyDoubtful": key_is_doubtful(track.camelot_key, track.key_estimate),
        "keyEstimate": (
            None
            if track.key_estimate is None
            else {"edma": track.key_estimate.edma.camelot, "bgate": track.key_estimate.bgate.camelot}
        ),
        "energy": track.energy_level,
        "duration": track.duration,
        "genre": track.genre or "",
        # Crear lista asks whether to use the opening track's decade (S8); unknown is None.
        "year": known_release_year(track),
        "audioFormat": track.audio_format,
        "audioCodec": track.audio_codec,
        "bitrateKbps": track.bitrate_kbps,
        "bitrateMode": track.bitrate_mode,
        "status": track.metadata_status,
        "missingFields": list(track.missing_required_fields),
    }


def _text(value: Any, label: str, maximum: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\x00" in value:
        raise BackendError("invalid_params", f"Invalid {label}")
    return value.strip()
