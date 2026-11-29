"""Library metadata models for scanned audio tracks."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from xfinaudio.audio.danceability import DanceabilityProfile
from xfinaudio.audio.key_estimate import KeyEstimate
from xfinaudio.audio.loudness import LoudnessProfile
from xfinaudio.audio.spectral_profile import EdgeSpectralProfile, SpectralProfile
from xfinaudio.audio.tonal_profile import TonalProfile

MetadataStatus = Literal["complete", "incomplete"]


class TrackRecord(BaseModel):
    """Normalized track metadata captured by the HELP-4 scanner."""

    model_config = ConfigDict(frozen=True)

    path: str
    title: str | None = None
    artist: str | None = None
    bpm: float | None = None
    camelot_key: str | None = None
    energy_level: int | None = None
    energy_in: int | None = None
    energy_out: int | None = None
    energy_peak: int | None = None
    duration: float | None = None
    genre: str | None = None
    audio_format: str | None = None
    audio_codec: str | None = None
    bitrate_kbps: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    bitrate_mode: Literal["CBR", "VBR", "ABR"] | None = None
    # Optional and informational: excluded from metadata_status and
    # missing_required_fields so no completeness gate changes behavior.
    release_year: int | None = None
    # Serato beatgrid facts (metadata/serato_beatgrid.py). Informational like
    # release_year: never part of metadata_status. ``tempo_variable`` is True
    # when Serato's grid has more than one marker and its segment tempos spread
    # more than 2 % (VARIABLE_TEMPO_SPREAD_PERCENT); None counts mean no grid.
    tempo_variable: bool = False
    tempo_marker_count: int | None = Field(default=None, ge=1)
    serato_bpm: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    tags: list[str] = Field(default_factory=list)
    metadata_status: MetadataStatus = "incomplete"
    missing_required_fields: list[str] = Field(default_factory=list)
    source_fields: dict[str, str] = Field(default_factory=dict)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)
    audio_md5: str | None = None
    spectral_profile: SpectralProfile | None = None
    danceability_profile: DanceabilityProfile | None = None
    edge_spectral_profile: EdgeSpectralProfile | None = None
    loudness_profile: LoudnessProfile | None = None
    tonal_profile: TonalProfile | None = None
    key_estimate: KeyEstimate | None = None
