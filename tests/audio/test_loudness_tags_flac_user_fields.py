"""S2: loudness write-back on real FLAC files never writes or changes the user's COMMENT/DESCRIPTION."""

from __future__ import annotations

from pathlib import Path
from shutil import copyfile

from mutagen.flac import FLAC

from xfinaudio.audio.loudness import LoudnessProfile, LoudnessStatus
from xfinaudio.audio.loudness_tags import LoudnessTagWriteStatus, recover_loudness_profile, write_loudness_tags
from xfinaudio.library.scan_service import read_mutagen_tags

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "loudness" / "synthetic_tone_1khz.flac"
_USER_COMMENT = "8A – Energía 7 · notas del DJ ✓"
_USER_DESCRIPTION = "1B - 02:53"
_PAYLOAD = "lufs=-9.8;lra=4.2;dbtp=-0.7;v=2;engine=ffmpeg-test"
_OLD_LOUDNESS_LINE = "-9.8 LUFS · 4.2 LRA · -0.7 dBTP"


def measured_profile(lufs: float = -9.84, lra: float = 4.23, dbtp: float = -0.74) -> LoudnessProfile:
    return LoudnessProfile(
        lufs_integrated=lufs,
        loudness_range_lra=lra,
        true_peak_dbtp=dbtp,
        status=LoudnessStatus.MEASURED,
        engine_fingerprint="ffmpeg-test",
    )


def flac_copy(tmp_path: Path, **tags: list[str]) -> Path:
    path = tmp_path / "track.flac"
    copyfile(_FIXTURE, path)
    audio = FLAC(path)
    if audio.tags is None:
        audio.add_tags()
    for key, values in tags.items():
        audio[key] = values
    audio.save()
    return path


def vorbis_values(path: Path, key: str) -> list[str]:
    """Every stored value of one Vorbis field (case-insensitive), in file order."""
    values = FLAC(path).get(key)
    return [str(value) for value in values] if values else []


def test_user_comment_is_kept_byte_for_byte_after_loudness_is_written(tmp_path: Path) -> None:
    path = flac_copy(tmp_path, COMMENT=[_USER_COMMENT, "second note"])

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED

    comments = vorbis_values(path, "COMMENT")
    assert comments == [_USER_COMMENT, "second note"]
    assert [value.encode("utf-8") for value in comments] == [
        _USER_COMMENT.encode("utf-8"),
        b"second note",
    ]


def test_user_description_is_kept_byte_for_byte_after_loudness_is_written(tmp_path: Path) -> None:
    path = flac_copy(tmp_path, DESCRIPTION=[_USER_DESCRIPTION])

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED

    descriptions = vorbis_values(path, "DESCRIPTION")
    assert descriptions == [_USER_DESCRIPTION]
    assert descriptions[0].encode("utf-8") == _USER_DESCRIPTION.encode("utf-8")


def test_file_without_comment_or_description_gets_only_the_loudness_tag(tmp_path: Path) -> None:
    path = flac_copy(tmp_path)

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED

    assert vorbis_values(path, "COMMENT") == []
    assert vorbis_values(path, "DESCRIPTION") == []
    assert vorbis_values(path, "XFINAUDIO_LOUDNESS") == [_PAYLOAD]


def test_loudness_round_trips_through_the_public_read_path(tmp_path: Path) -> None:
    path = flac_copy(tmp_path, COMMENT=[_USER_COMMENT])

    write_loudness_tags(path, measured_profile())
    tags = read_mutagen_tags(path)
    assert tags is not None
    profile = recover_loudness_profile(path, tags, audio_md5="md5")

    assert profile is not None
    assert (profile.lufs_integrated, profile.loudness_range_lra, profile.true_peak_dbtp) == (-9.8, 4.2, -0.7)
    assert profile.status is LoudnessStatus.MEASURED
    assert profile.engine_fingerprint == "ffmpeg-test"
    assert profile.source_size_bytes == path.stat().st_size


def test_file_written_by_the_old_version_still_reads_and_its_comment_is_left_as_is(tmp_path: Path) -> None:
    path = flac_copy(
        tmp_path,
        COMMENT=[_OLD_LOUDNESS_LINE],
        DESCRIPTION=[f"{_USER_DESCRIPTION} · {_OLD_LOUDNESS_LINE}"],
        XFINAUDIO_LOUDNESS=[_PAYLOAD],
    )
    tags = read_mutagen_tags(path)
    assert tags is not None

    profile = recover_loudness_profile(path, tags)
    assert profile is not None
    assert (profile.lufs_integrated, profile.loudness_range_lra, profile.true_peak_dbtp) == (-9.8, 4.2, -0.7)

    before = path.read_bytes()
    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.UNCHANGED
    assert path.read_bytes() == before

    assert write_loudness_tags(path, measured_profile(-7.7, 3.1, -0.2)).status is LoudnessTagWriteStatus.CHANGED
    assert vorbis_values(path, "COMMENT") == [_OLD_LOUDNESS_LINE]
    assert vorbis_values(path, "DESCRIPTION") == [f"{_USER_DESCRIPTION} · {_OLD_LOUDNESS_LINE}"]
    assert vorbis_values(path, "XFINAUDIO_LOUDNESS") == ["lufs=-7.7;lra=3.1;dbtp=-0.2;v=2;engine=ffmpeg-test"]


def test_rewriting_loudness_does_not_duplicate_tags(tmp_path: Path) -> None:
    path = flac_copy(tmp_path, COMMENT=[_USER_COMMENT], DESCRIPTION=[_USER_DESCRIPTION])

    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.CHANGED
    after_first = path.read_bytes()
    assert write_loudness_tags(path, measured_profile()).status is LoudnessTagWriteStatus.UNCHANGED
    assert path.read_bytes() == after_first
    assert write_loudness_tags(path, measured_profile(-7.7, 3.1, -0.2)).status is LoudnessTagWriteStatus.CHANGED

    assert sorted(name.upper() for name in FLAC(path)) == ["COMMENT", "DESCRIPTION", "XFINAUDIO_LOUDNESS"]
    assert vorbis_values(path, "XFINAUDIO_LOUDNESS") == ["lufs=-7.7;lra=3.1;dbtp=-0.2;v=2;engine=ffmpeg-test"]
    assert vorbis_values(path, "COMMENT") == [_USER_COMMENT]
    assert vorbis_values(path, "DESCRIPTION") == [_USER_DESCRIPTION]
