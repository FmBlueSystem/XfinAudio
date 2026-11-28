"""Format-aware, idempotent loudness tag write-back boundary."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from mutagen._file import File as MutagenFile
from mutagen.id3 import TXXX
from mutagen.mp4 import AtomDataType, MP4FreeForm

from xfinaudio.audio.loudness import CURRENT_LOUDNESS_VERSION, LoudnessProfile, LoudnessStatus, is_complete_measurement

_LOUDNESS_TAG = "XFINAUDIO_LOUDNESS"
_ID3_SUFFIXES = frozenset({".mp3", ".wav", ".aif", ".aiff"})
_FLAC_SUFFIX = ".flac"
_MP4_SUFFIXES = frozenset({".m4a"})
MP4_LOUDNESS_TAG = f"----:com.bluesystemio.xfinaudio:{_LOUDNESS_TAG}"

# Comment and description fields belong to the user (FLAC COMMENT/DESCRIPTION, ID3
# COMM, MP4 ©cmt/desc; Serato shows a FLAC DESCRIPTION as its comment column), so
# loudness lives only in its own tag: FLAC XFINAUDIO_LOUDNESS, ID3
# TXXX:XFINAUDIO_LOUDNESS, MP4 MP4_LOUDNESS_TAG. Files written by older versions keep
# their loudness line in the comment untouched; reading back uses the structured tag,
# which those versions also wrote next to the comment.

AudioLoader = Callable[[Path], Any | None]
AudioSaver = Callable[[Any], None]


class LoudnessTagWriteStatus(StrEnum):
    """Outcome that WU3c can use to order persistence after a tag write."""

    CHANGED = "changed"
    UNCHANGED = "unchanged"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class LoudnessTagWriteResult:
    status: LoudnessTagWriteStatus


def write_loudness_tags(
    path: Path | str,
    profile: LoudnessProfile,
    *,
    load_audio: AudioLoader | None = None,
    save_audio: AudioSaver | None = None,
) -> LoudnessTagWriteResult:
    """Overwrite current-version loudness tags only when a complete measured profile differs."""
    target = Path(path)
    if not is_complete_measurement(profile) or _tag_family(target) is None:
        return LoudnessTagWriteResult(LoudnessTagWriteStatus.UNSUPPORTED)

    audio = (load_audio or _load_mutagen_audio)(target)
    tags = _ensure_tags(audio)
    if tags is None:
        return LoudnessTagWriteResult(LoudnessTagWriteStatus.UNSUPPORTED)

    payload = _formatted_payload(profile)
    changed = (
        _apply_flac_tags(tags, payload)
        if target.suffix.lower() == _FLAC_SUFFIX
        else _apply_mp4_tags(tags, payload)
        if target.suffix.lower() in _MP4_SUFFIXES
        else _apply_id3_tags(tags, payload)
    )
    if not changed:
        return LoudnessTagWriteResult(LoudnessTagWriteStatus.UNCHANGED)
    (save_audio or _save_mutagen_audio)(audio)
    return LoudnessTagWriteResult(LoudnessTagWriteStatus.CHANGED)


def recover_loudness_profile(
    path: Path | str, tags: Mapping[str, Any], *, audio_md5: str | None = None
) -> LoudnessProfile | None:
    """Recover only this app's current-version structured tag, stamped from current disk identity."""
    target = Path(path)
    family = _tag_family(target)
    if family == "vorbis":
        expected_key = _LOUDNESS_TAG
    elif family == "id3":
        expected_key = f"TXXX:{_LOUDNESS_TAG}"
    elif family == "mp4":
        expected_key = MP4_LOUDNESS_TAG
    else:
        return None
    payload = next(
        (
            _mp4_utf8_text(value) if family == "mp4" else _tag_text(value)
            for key, value in tags.items()
            if _matches_loudness_key(key, expected_key, family)
        ),
        None,
    )
    if payload is None or (values := _parse_payload(payload)) is None:
        return None
    try:
        stat = target.stat()
    except OSError:
        return None
    lufs, lra, dbtp, engine = values
    return LoudnessProfile(
        lufs_integrated=lufs,
        loudness_range_lra=lra,
        true_peak_dbtp=dbtp,
        status=LoudnessStatus.MEASURED,
        engine_fingerprint=engine,
        source_mtime_ns=stat.st_mtime_ns,
        source_size_bytes=stat.st_size,
        source_audio_md5=audio_md5 if family == "vorbis" else None,
    )


def _matches_loudness_key(key: Any, expected_key: str, family: str) -> bool:
    return str(key) == expected_key if family == "mp4" else str(key).casefold() == expected_key.casefold()


def _tag_text(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list | tuple) and len(value) == 1:
        return str(value[0])
    return None


def _parse_payload(payload: str) -> tuple[float, float, float, str] | None:
    fields: dict[str, str] = {}
    for part in payload.split(";"):
        key, separator, value = part.partition("=")
        key, value = key.strip(), value.strip()
        if not separator or not key or key in fields:
            return None
        fields[key] = value
    if (
        set(fields) != {"lufs", "lra", "dbtp", "v", "engine"}
        or fields["v"] != str(CURRENT_LOUDNESS_VERSION)
        or not fields["engine"]
    ):
        return None
    try:
        metrics = {key: float(fields[key]) for key in ("lufs", "lra", "dbtp")}
    except ValueError:
        return None
    if not all(math.isfinite(value) for value in metrics.values()) or metrics["lra"] < 0 or metrics["lufs"] <= -70:
        return None
    return metrics["lufs"], metrics["lra"], metrics["dbtp"], fields["engine"]


def _load_mutagen_audio(path: Path) -> Any | None:
    return MutagenFile(path, easy=False)


def _save_mutagen_audio(audio: Any) -> None:
    audio.save()


def _tag_family(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix == _FLAC_SUFFIX:
        return "vorbis"
    if suffix in _MP4_SUFFIXES:
        return "mp4"
    if suffix in _ID3_SUFFIXES:
        return "id3"
    return None


def _ensure_tags(audio: Any | None) -> Any | None:
    if audio is None:
        return None
    tags = getattr(audio, "tags", None)
    if tags is None and (add_tags := getattr(audio, "add_tags", None)) is not None:
        add_tags()
        tags = getattr(audio, "tags", None)
    return tags


def _formatted_payload(profile: LoudnessProfile) -> str:
    assert profile.lufs_integrated is not None
    assert profile.loudness_range_lra is not None
    assert profile.true_peak_dbtp is not None
    return (
        f"lufs={profile.lufs_integrated:.1f};lra={profile.loudness_range_lra:.1f};"
        f"dbtp={profile.true_peak_dbtp:.1f};v={CURRENT_LOUDNESS_VERSION};engine={profile.engine_fingerprint}"
    )


def _apply_flac_tags(tags: Any, payload: str) -> bool:
    if tags.get(_LOUDNESS_TAG) == [payload]:
        return False
    tags[_LOUDNESS_TAG] = [payload]
    return True


def _apply_mp4_tags(tags: Any, payload: str) -> bool:
    if _mp4_utf8_text(tags.get(MP4_LOUDNESS_TAG)) == payload:
        return False
    tags[MP4_LOUDNESS_TAG] = [MP4FreeForm(payload.encode("utf-8"), dataformat=AtomDataType.UTF8)]
    return True


def _mp4_utf8_text(value: Any) -> str | None:
    if not isinstance(value, list | tuple) or len(value) != 1:
        return None
    atom = value[0]
    if not isinstance(atom, MP4FreeForm) or atom.dataformat != AtomDataType.UTF8:
        return None
    try:
        return bytes(atom).decode("utf-8")
    except UnicodeDecodeError:
        return None


def _apply_id3_tags(tags: Any, payload: str) -> bool:
    structured = [frame for frame in tags.getall("TXXX") if frame.desc == _LOUDNESS_TAG]
    if len(structured) == 1 and structured[0].text == [payload]:
        return False
    tags.delall(f"TXXX:{_LOUDNESS_TAG}")
    tags.add(TXXX(encoding=3, desc=_LOUDNESS_TAG, text=[payload]))
    return True


__all__ = ["LoudnessTagWriteResult", "LoudnessTagWriteStatus", "recover_loudness_profile", "write_loudness_tags"]
