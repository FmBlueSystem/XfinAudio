"""S2 (L3): ID3 (MP3/WAV/AIFF) and MP4 loudness lives only in its own tag; user comments stay untouched."""

from __future__ import annotations

from pathlib import Path
from shutil import copyfile
from typing import Any

import pytest
from mutagen._file import File as MutagenFile
from mutagen.id3 import COMM, TXXX
from mutagen.mp4 import MP4, AtomDataType, MP4FreeForm

from xfinaudio.audio.loudness import LoudnessProfile, LoudnessStatus
from xfinaudio.audio.loudness_tags import (
    MP4_LOUDNESS_TAG,
    LoudnessTagWriteStatus,
    recover_loudness_profile,
    write_loudness_tags,
)
from xfinaudio.library.scan_service import read_mutagen_tags

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "loudness"
_ID3_FIXTURES = {
    ".mp3": _FIXTURES / "synthetic_tone_1khz_1s.mp3",
    ".wav": _FIXTURES / "synthetic_tone_1khz.wav",
    ".aiff": _FIXTURES / "synthetic_tone_1khz_1s.aiff",
}
_M4A_FIXTURE = _FIXTURES / "synthetic_tone_1khz_aac.m4a"
_USER_COMMENT = "8A – Energía 7 · notas del DJ ✓"
_OLD_LOUDNESS_LINE = "-9.8 LUFS · 4.2 LRA · -0.7 dBTP"
_PAYLOAD = "lufs=-9.8;lra=4.2;dbtp=-0.7;v=2;engine=ffmpeg-test"
_NEW_PAYLOAD = "lufs=-7.7;lra=3.1;dbtp=-0.2;v=2;engine=ffmpeg-test"


def measured_profile(lufs: float = -9.84, lra: float = 4.23, dbtp: float = -0.74) -> LoudnessProfile:
    return LoudnessProfile(
        lufs_integrated=lufs,
        loudness_range_lra=lra,
        true_peak_dbtp=dbtp,
        status=LoudnessStatus.MEASURED,
        engine_fingerprint="ffmpeg-test",
    )


def _id3_tags(path: Path) -> Any:
    audio = MutagenFile(path)
    assert audio is not None
    assert audio.tags is not None
    return audio.tags


def id3_copy(tmp_path: Path, suffix: str, frames: list[Any]) -> Path:
    path = tmp_path / f"track{suffix}"
    copyfile(_ID3_FIXTURES[suffix], path)
    audio = MutagenFile(path)
    assert audio is not None
    if audio.tags is None:
        audio.add_tags()
    for frame in frames:
        audio.tags.add(frame)
    audio.save()
    return path


def comment_frames(path: Path) -> list[tuple[str, str, int, list[bytes]]]:
    """Every COMM frame as (lang, desc, encoding, UTF-8 bytes of each text value)."""
    return sorted(
        (frame.lang, frame.desc, int(frame.encoding), [str(text).encode("utf-8") for text in frame.text])
        for frame in _id3_tags(path).getall("COMM")
    )


def structured_frames(path: Path) -> list[list[str]]:
    return [list(frame.text) for frame in _id3_tags(path).getall("TXXX") if frame.desc == "XFINAUDIO_LOUDNESS"]


def user_comments() -> list[Any]:
    return [
        COMM(encoding=3, lang="eng", desc="", text=[_USER_COMMENT]),
        COMM(encoding=3, lang="eng", desc="Songs-DB_Custom1", text=["mi etiqueta"]),
    ]


def assert_recovers(path: Path, lufs: float, lra: float, dbtp: float) -> None:
    tags = read_mutagen_tags(path)
    assert tags is not None
    profile = recover_loudness_profile(path, tags)
    assert profile is not None
    assert (profile.lufs_integrated, profile.loudness_range_lra, profile.true_peak_dbtp) == (lufs, lra, dbtp)
    assert profile.status is LoudnessStatus.MEASURED
    assert profile.engine_fingerprint == "ffmpeg-test"


@pytest.mark.parametrize("suffix", sorted(_ID3_FIXTURES))
def test_id3_user_comments_are_kept_byte_for_byte(tmp_path: Path, suffix: str) -> None:
    path = id3_copy(tmp_path, suffix, user_comments())
    before = comment_frames(path)
    assert ("eng", "", 3, [_USER_COMMENT.encode("utf-8")]) in before

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED

    assert comment_frames(path) == before
    assert structured_frames(path) == [[_PAYLOAD]]


@pytest.mark.parametrize("suffix", sorted(_ID3_FIXTURES))
def test_id3_file_without_comment_gets_no_comment(tmp_path: Path, suffix: str) -> None:
    path = id3_copy(tmp_path, suffix, [])

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED

    assert comment_frames(path) == []
    assert structured_frames(path) == [[_PAYLOAD]]


@pytest.mark.parametrize("suffix", sorted(_ID3_FIXTURES))
def test_id3_loudness_round_trips(tmp_path: Path, suffix: str) -> None:
    path = id3_copy(tmp_path, suffix, user_comments())

    write_loudness_tags(path, measured_profile())

    assert_recovers(path, -9.8, 4.2, -0.7)


@pytest.mark.parametrize("suffix", sorted(_ID3_FIXTURES))
def test_id3_old_version_file_reads_and_keeps_its_comment(tmp_path: Path, suffix: str) -> None:
    path = id3_copy(
        tmp_path,
        suffix,
        [
            COMM(encoding=3, lang="eng", desc="", text=[_OLD_LOUDNESS_LINE]),
            TXXX(encoding=3, desc="XFINAUDIO_LOUDNESS", text=[_PAYLOAD]),
        ],
    )
    old_comments = comment_frames(path)
    assert_recovers(path, -9.8, 4.2, -0.7)

    before = path.read_bytes()
    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.UNCHANGED
    assert path.read_bytes() == before

    assert write_loudness_tags(path, measured_profile(-7.7, 3.1, -0.2)).status is LoudnessTagWriteStatus.CHANGED
    assert comment_frames(path) == old_comments
    assert structured_frames(path) == [[_NEW_PAYLOAD]]
    assert_recovers(path, -7.7, 3.1, -0.2)


@pytest.mark.parametrize("suffix", sorted(_ID3_FIXTURES))
def test_id3_rewrite_does_not_duplicate_tags(tmp_path: Path, suffix: str) -> None:
    path = id3_copy(tmp_path, suffix, user_comments())
    comments = comment_frames(path)

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED
    after_first = path.read_bytes()
    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.UNCHANGED
    assert path.read_bytes() == after_first
    assert write_loudness_tags(path, measured_profile(-7.7, 3.1, -0.2)).status is LoudnessTagWriteStatus.CHANGED

    assert structured_frames(path) == [[_NEW_PAYLOAD]]
    assert comment_frames(path) == comments
    assert sorted(_id3_tags(path).keys()) == sorted(
        ["COMM::eng", "COMM:Songs-DB_Custom1:eng", "TXXX:XFINAUDIO_LOUDNESS"]
    )


def m4a_copy(tmp_path: Path, **atoms: list[Any]) -> Path:
    path = tmp_path / "track.m4a"
    copyfile(_M4A_FIXTURE, path)
    audio = MP4(path)
    assert audio.tags is not None
    for key, values in atoms.items():
        audio.tags[key] = values
    audio.save()
    return path


def m4a_tags(path: Path) -> Any:
    tags = MP4(path).tags
    assert tags is not None
    return tags


def m4a_text(path: Path, key: str) -> list[bytes] | None:
    values = m4a_tags(path).get(key)
    return None if values is None else [str(value).encode("utf-8") for value in values]


def m4a_payloads(path: Path) -> list[bytes]:
    return [bytes(value) for value in m4a_tags(path).get(MP4_LOUDNESS_TAG, [])]


_USER_ATOMS: dict[str, list[Any]] = {"©cmt": [_USER_COMMENT], "desc": ["1B - 02:53"]}


def test_m4a_user_comment_and_description_are_kept_byte_for_byte(tmp_path: Path) -> None:
    path = m4a_copy(tmp_path, **_USER_ATOMS)

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED

    assert m4a_text(path, "©cmt") == [_USER_COMMENT.encode("utf-8")]
    assert m4a_text(path, "desc") == [b"1B - 02:53"]
    assert m4a_payloads(path) == [_PAYLOAD.encode("utf-8")]


def test_m4a_file_without_comment_gets_no_comment(tmp_path: Path) -> None:
    path = m4a_copy(tmp_path)

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED

    assert m4a_text(path, "©cmt") is None
    assert m4a_text(path, "desc") is None


def test_m4a_loudness_round_trips(tmp_path: Path) -> None:
    path = m4a_copy(tmp_path, **_USER_ATOMS)

    write_loudness_tags(path, measured_profile())

    assert_recovers(path, -9.8, 4.2, -0.7)


def test_m4a_old_version_file_reads_and_keeps_its_comment(tmp_path: Path) -> None:
    path = m4a_copy(
        tmp_path,
        **{
            "©cmt": [_OLD_LOUDNESS_LINE],
            MP4_LOUDNESS_TAG: [MP4FreeForm(_PAYLOAD.encode("utf-8"), dataformat=AtomDataType.UTF8)],
        },
    )
    assert_recovers(path, -9.8, 4.2, -0.7)

    before = path.read_bytes()
    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.UNCHANGED
    assert path.read_bytes() == before

    assert write_loudness_tags(path, measured_profile(-7.7, 3.1, -0.2)).status is LoudnessTagWriteStatus.CHANGED
    assert m4a_text(path, "©cmt") == [_OLD_LOUDNESS_LINE.encode("utf-8")]
    assert m4a_payloads(path) == [_NEW_PAYLOAD.encode("utf-8")]
    assert_recovers(path, -7.7, 3.1, -0.2)


def test_m4a_rewrite_does_not_duplicate_tags(tmp_path: Path) -> None:
    path = m4a_copy(tmp_path, **_USER_ATOMS)
    keys_before = set(m4a_tags(path).keys())

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED
    after_first = path.read_bytes()
    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.UNCHANGED
    assert path.read_bytes() == after_first
    assert write_loudness_tags(path, measured_profile(-7.7, 3.1, -0.2)).status is LoudnessTagWriteStatus.CHANGED

    assert set(m4a_tags(path).keys()) == keys_before | {MP4_LOUDNESS_TAG}
    assert m4a_payloads(path) == [_NEW_PAYLOAD.encode("utf-8")]
    assert m4a_text(path, "©cmt") == [_USER_COMMENT.encode("utf-8")]
    assert m4a_text(path, "desc") == [b"1B - 02:53"]
