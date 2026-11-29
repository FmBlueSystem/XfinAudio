"""SQLite persistence for scanned track records."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any
from uuid import uuid4

from xfinaudio.audio.danceability import (
    CURRENT_DANCEABILITY_VERSION,
    DanceabilityProfile,
)
from xfinaudio.audio.key_estimate import CURRENT_KEY_ESTIMATE_VERSION, KeyEstimate
from xfinaudio.audio.loudness import CURRENT_LOUDNESS_VERSION, LoudnessProfile
from xfinaudio.audio.spectral_profile import (
    CURRENT_ANALYSIS_VERSION,
    CURRENT_EDGE_ANALYSIS_VERSION,
    EdgeSpectralProfile,
    SpectralProfile,
    dominant_color_for_ratios,
)
from xfinaudio.audio.tonal_profile import CURRENT_TONAL_VERSION, TonalProfile
from xfinaudio.library.models import TrackRecord
from xfinaudio.library.sqlite_connection import database_connection
from xfinaudio.metadata.mixedinkey_contract import PARSED_TAG_KEYS

# v8 adds the Serato beatgrid facts: tempo_variable, tempo_marker_count, serato_bpm.
# v9 adds key_estimate_json: the essentia edma/bgate key estimate (audio/key_estimate.py).
SCHEMA_VERSION = 9

LOGGER = logging.getLogger(__name__)

# Schema version that introduced the PARSED_TAG_KEYS allowlist for raw metadata
# (see library/scan_service.py). Databases older than this still hold blobs the
# parser never reads and are trimmed once on open. Named rather than inlined so a
# later SCHEMA_VERSION bump cannot silently disable or widen the trim.
_RAW_METADATA_ALLOWLIST_SCHEMA_VERSION = 4

# Bound placeholders per IN (...) clause. Modern SQLite allows 32766, older
# builds only 999; 900 stays safe everywhere and keeps queries small.
_MAX_QUERY_VARIABLES = 900
# Pre-migration copies kept next to the database. Two recover one failed upgrade
# without letting repeated downgrades fill the data directory; the copy of the
# migration that just ran is never among the ones dropped.
_SCHEMA_BACKUP_KEEP = 2
_METADATA_REFRESH_SUFFIXES = frozenset({".mp3", ".flac", ".wav", ".aif", ".aiff", ".m4a"})


class DatabaseSchemaError(RuntimeError):
    """Base error for unsupported or unsafe SQLite schema states."""


class UnsupportedDatabaseVersionError(DatabaseSchemaError):
    """Raised when a database was created by a newer unsupported schema."""


class DatabaseBackupError(DatabaseSchemaError):
    """Raised when the pre-migration copy cannot be created or verified."""


def _copy_database(source_path: Path, target_path: Path) -> None:
    """Copy a live database with the SQLite backup API, never a plain file copy.

    A byte copy of an open database can capture a torn page or miss the journal;
    ``Connection.backup`` copies a consistent snapshot of the committed state.
    """
    with database_connection(source_path) as source:
        target = sqlite3.connect(target_path)
        try:
            source.backup(target)
        finally:
            target.close()


def _database_user_version(path: Path) -> int:
    """Return the ``user_version`` of a database file the application owns."""
    with sqlite3.connect(path) as connection:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


def _discard(path: Path) -> None:
    """Best-effort removal of a scratch or expired file beside the database."""
    with contextlib.suppress(OSError):
        path.unlink()


def _modified_ns(path: Path) -> int:
    """Order backups by age; a file that vanished mid-prune sorts as oldest."""
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def _sync_directory(path: Path) -> None:
    """Persist a rename; best effort, since some filesystems reject it."""
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


class TrackRepository:
    """Persist scanned track metadata in an application-owned SQLite database."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self._initialize()

    def save_scan_results(
        self,
        records: Iterable[TrackRecord],
        *,
        pruned_root: Path | str | None = None,
    ) -> None:
        """Upsert scanned tracks and optionally prune absent rows below one root."""
        record_list = list(records)
        with self._connect() as connection:
            # Energy cues are cheap tag-derived values, so a rescan replaces
            # them directly rather than preserving stale values like a profile.
            # The mtime branch alone discarded 1,266 byte-identical files on a
            # real re-scan, so prefer the FLAC audio checksum when available.
            # release_year is tag-derived too, but a later scan may legitimately
            # stop exposing it (a re-tag in another tool drops the date frame).
            # Preferring the new value when present and keeping the stored one
            # when the new scan is NULL preserves a year the user already saw
            # while still accepting corrections, matching the loudness CASE.
            connection.executemany(
                """
                INSERT INTO tracks (
                    path, title, artist, bpm, camelot_key, energy_level,
                    energy_in, energy_out, energy_peak, duration, genre, release_year, tags_json,
                    metadata_status, missing_required_fields_json, source_fields_json, raw_metadata_json,
                    audio_md5, spectral_profile_json, danceability_profile_json,
                    edge_spectral_profile_json, tonal_profile_json, loudness_profile_json,
                    file_mtime_ns, file_size_bytes, audio_format, audio_codec, bitrate_kbps, bitrate_mode,
                    tempo_variable, tempo_marker_count, serato_bpm
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                ON CONFLICT(path) DO UPDATE SET
                    tempo_variable = excluded.tempo_variable,
                    tempo_marker_count = excluded.tempo_marker_count,
                    serato_bpm = excluded.serato_bpm,
                    audio_format = excluded.audio_format,
                    audio_codec = excluded.audio_codec,
                    bitrate_kbps = excluded.bitrate_kbps,
                    bitrate_mode = excluded.bitrate_mode,
                    title = excluded.title,
                    artist = excluded.artist,
                    bpm = excluded.bpm,
                    camelot_key = excluded.camelot_key,
                    energy_level = excluded.energy_level,
                    energy_in = excluded.energy_in,
                    energy_out = excluded.energy_out,
                    energy_peak = excluded.energy_peak,
                    duration = excluded.duration,
                    genre = excluded.genre,
                    release_year = CASE
                        WHEN excluded.release_year IS NOT NULL THEN excluded.release_year
                        ELSE tracks.release_year
                    END,
                    tags_json = excluded.tags_json,
                    metadata_status = excluded.metadata_status,
                    missing_required_fields_json = excluded.missing_required_fields_json,
                    source_fields_json = excluded.source_fields_json,
                    raw_metadata_json = excluded.raw_metadata_json,
                    audio_md5 = excluded.audio_md5,
                    spectral_profile_json = CASE
                        WHEN excluded.spectral_profile_json IS NOT NULL THEN excluded.spectral_profile_json
                        WHEN tracks.audio_md5 IS NOT NULL
                             AND tracks.audio_md5 = excluded.audio_md5
                            THEN tracks.spectral_profile_json
                        WHEN tracks.file_mtime_ns = excluded.file_mtime_ns
                             AND tracks.file_size_bytes = excluded.file_size_bytes
                            THEN tracks.spectral_profile_json
                        ELSE NULL
                    END,
                    danceability_profile_json = CASE
                        WHEN excluded.danceability_profile_json IS NOT NULL
                            THEN excluded.danceability_profile_json
                        WHEN tracks.audio_md5 IS NOT NULL
                             AND tracks.audio_md5 = excluded.audio_md5
                            THEN tracks.danceability_profile_json
                        WHEN tracks.file_mtime_ns = excluded.file_mtime_ns
                             AND tracks.file_size_bytes = excluded.file_size_bytes
                            THEN tracks.danceability_profile_json
                        ELSE NULL
                    END,
                    edge_spectral_profile_json = CASE
                        WHEN excluded.edge_spectral_profile_json IS NOT NULL
                            THEN excluded.edge_spectral_profile_json
                        WHEN tracks.audio_md5 IS NOT NULL
                             AND tracks.audio_md5 = excluded.audio_md5
                            THEN tracks.edge_spectral_profile_json
                        WHEN tracks.file_mtime_ns = excluded.file_mtime_ns
                             AND tracks.file_size_bytes = excluded.file_size_bytes
                            THEN tracks.edge_spectral_profile_json
                        ELSE NULL
                    END,
                    tonal_profile_json = CASE
                        WHEN excluded.tonal_profile_json IS NOT NULL THEN excluded.tonal_profile_json
                        WHEN tracks.audio_md5 IS NOT NULL
                             AND tracks.audio_md5 = excluded.audio_md5
                            THEN tracks.tonal_profile_json
                        WHEN tracks.file_mtime_ns = excluded.file_mtime_ns
                             AND tracks.file_size_bytes = excluded.file_size_bytes
                            THEN tracks.tonal_profile_json
                        ELSE NULL
                    END,
                    loudness_profile_json = CASE
                        WHEN tracks.loudness_profile_json IS NULL THEN excluded.loudness_profile_json
                        ELSE tracks.loudness_profile_json
                    END,
                    file_mtime_ns = excluded.file_mtime_ns,
                    file_size_bytes = excluded.file_size_bytes
                """,
                [self._record_to_row(record) for record in record_list],
            )
            if pruned_root is not None:
                # Pruning is opt-in and scoped because an unscoped delete would
                # erase every other folder the DJ has scanned. Compare only with
                # scan-returned paths—not current disk existence—so a missing or
                # temporarily unmounted path is not rejected here.
                root = Path(pruned_root)
                returned_paths = {Path(record.path) for record in record_list}
                stored_paths = (Path(row["path"]) for row in connection.execute("SELECT path FROM tracks"))
                pruned_paths = [
                    str(path) for path in stored_paths if path.is_relative_to(root) and path not in returned_paths
                ]
                connection.executemany("DELETE FROM tracks WHERE path = ?", [(path,) for path in pruned_paths])

    def list_tracks(self) -> list[TrackRecord]:
        """Return persisted tracks ordered deterministically by path."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT path, title, artist, bpm, camelot_key, energy_level,
                       audio_format, audio_codec, bitrate_kbps, bitrate_mode,
                       energy_in, energy_out, energy_peak, duration, genre, release_year, tags_json,
                       metadata_status, missing_required_fields_json, source_fields_json, raw_metadata_json,
                       audio_md5, spectral_profile_json, danceability_profile_json,
                       edge_spectral_profile_json, tonal_profile_json, loudness_profile_json,
                       tempo_variable, tempo_marker_count, serato_bpm, key_estimate_json
                FROM tracks
                ORDER BY path
                """
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def list_display_tracks(self) -> list[TrackRecord]:
        """Return persisted tracks for UI display without loading large raw metadata blobs."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT path, title, artist, bpm, camelot_key, energy_level,
                       audio_format, audio_codec, bitrate_kbps, bitrate_mode,
                       energy_in, energy_out, energy_peak, duration, genre, release_year, tags_json,
                       metadata_status, missing_required_fields_json, spectral_profile_json,
                       danceability_profile_json, edge_spectral_profile_json, tonal_profile_json,
                       loudness_profile_json, audio_md5, file_mtime_ns, file_size_bytes,
                       tempo_variable, tempo_marker_count, serato_bpm, key_estimate_json
                FROM tracks
                ORDER BY path
                """
            ).fetchall()
        return [self._display_row_to_record(row) for row in rows]

    def update_spectral_profile(
        self,
        path: str,
        profile: SpectralProfile,
        *,
        expected_file_identity: tuple[int, int] | None = None,
    ) -> bool:
        """Persist a spectral profile for a single track, updating file identity fields.

        Returns ``True`` if the track existed and was updated.
        """
        mtime_ns: int | None = None
        size_bytes: int | None = None
        try:
            stat = Path(path).stat()
            mtime_ns = stat.st_mtime_ns
            size_bytes = stat.st_size
        except OSError:
            pass
        if expected_file_identity is not None and (mtime_ns, size_bytes) != expected_file_identity:
            return False
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tracks
                SET spectral_profile_json = ?,
                    danceability_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN danceability_profile_json
                        ELSE NULL
                    END,
                    edge_spectral_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN edge_spectral_profile_json
                        ELSE NULL
                    END,
                    tonal_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN tonal_profile_json
                        ELSE NULL
                    END,
                    file_mtime_ns = ?,
                    file_size_bytes = ?
                WHERE path = ?
                """,
                (
                    _serialize_profile(profile),
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    path,
                ),
            )
            return cursor.rowcount > 0

    def load_spectral_profile_cache(
        self,
        paths: Iterable[str],
    ) -> dict[str, tuple[int, int, SpectralProfile]]:
        """Return cached spectral profiles whose file identity fields are present.

        The returned mapping is ``path -> (mtime_ns, size_bytes, profile)`` and is
        suitable for passing to the batch analyzer's cache.
        """
        path_list = list(paths)
        if not path_list:
            return {}
        cache: dict[str, tuple[int, int, SpectralProfile]] = {}
        with self._connect() as connection:
            for start in range(0, len(path_list), _MAX_QUERY_VARIABLES):
                chunk = path_list[start : start + _MAX_QUERY_VARIABLES]
                placeholders = ",".join("?" * len(chunk))
                query = f"""
                    SELECT path, file_mtime_ns, file_size_bytes, spectral_profile_json
                    FROM tracks
                    WHERE path IN ({placeholders})
                      AND file_mtime_ns IS NOT NULL
                      AND file_size_bytes IS NOT NULL
                      AND spectral_profile_json IS NOT NULL
                """
                for row in connection.execute(query, chunk):
                    profile = _deserialize_profile(row["spectral_profile_json"], path=row["path"])
                    if profile is not None and profile.analysis_version == CURRENT_ANALYSIS_VERSION:
                        cache[row["path"]] = (row["file_mtime_ns"], row["file_size_bytes"], profile)
        return cache

    def update_danceability_profile(
        self,
        path: str,
        profile: DanceabilityProfile,
        *,
        expected_file_identity: tuple[int, int] | None = None,
    ) -> bool:
        """Persist a danceability profile for a track and refresh its file identity."""
        mtime_ns: int | None = None
        size_bytes: int | None = None
        try:
            stat = Path(path).stat()
            mtime_ns = stat.st_mtime_ns
            size_bytes = stat.st_size
        except OSError:
            pass
        if expected_file_identity is not None and (mtime_ns, size_bytes) != expected_file_identity:
            return False
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tracks
                SET spectral_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN spectral_profile_json
                        ELSE NULL
                    END,
                    danceability_profile_json = ?,
                    edge_spectral_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN edge_spectral_profile_json
                        ELSE NULL
                    END,
                    tonal_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN tonal_profile_json
                        ELSE NULL
                    END,
                    file_mtime_ns = ?,
                    file_size_bytes = ?
                WHERE path = ?
                """,
                (
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    _serialize_danceability_profile(profile),
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    path,
                ),
            )
            return cursor.rowcount > 0

    def load_danceability_profile_cache(
        self,
        paths: Iterable[str],
    ) -> dict[str, tuple[int, int, DanceabilityProfile]]:
        """Return current cached danceability profiles with file identity."""
        path_list = list(paths)
        if not path_list:
            return {}
        cache: dict[str, tuple[int, int, DanceabilityProfile]] = {}
        with self._connect() as connection:
            for start in range(0, len(path_list), _MAX_QUERY_VARIABLES):
                chunk = path_list[start : start + _MAX_QUERY_VARIABLES]
                placeholders = ",".join("?" * len(chunk))
                query = f"""
                    SELECT path, file_mtime_ns, file_size_bytes, danceability_profile_json
                    FROM tracks
                    WHERE path IN ({placeholders})
                      AND file_mtime_ns IS NOT NULL
                      AND file_size_bytes IS NOT NULL
                      AND danceability_profile_json IS NOT NULL
                """
                for row in connection.execute(query, chunk):
                    profile = _deserialize_danceability_profile(row["danceability_profile_json"], path=row["path"])
                    if profile is not None and profile.analysis_version == CURRENT_DANCEABILITY_VERSION:
                        cache[row["path"]] = (row["file_mtime_ns"], row["file_size_bytes"], profile)
        return cache

    def update_edge_spectral_profile(
        self,
        path: str,
        profile: EdgeSpectralProfile,
        *,
        expected_file_identity: tuple[int, int] | None = None,
    ) -> bool:
        """Persist an edge spectral profile and refresh its file identity."""
        mtime_ns: int | None = None
        size_bytes: int | None = None
        try:
            stat = Path(path).stat()
            mtime_ns = stat.st_mtime_ns
            size_bytes = stat.st_size
        except OSError:
            pass
        if expected_file_identity is not None and (mtime_ns, size_bytes) != expected_file_identity:
            return False
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tracks
                SET spectral_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN spectral_profile_json
                        ELSE NULL
                    END,
                    danceability_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN danceability_profile_json
                        ELSE NULL
                    END,
                    edge_spectral_profile_json = ?,
                    tonal_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN tonal_profile_json
                        ELSE NULL
                    END,
                    file_mtime_ns = ?,
                    file_size_bytes = ?
                WHERE path = ?
                """,
                (
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    _serialize_edge_spectral_profile(profile),
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    path,
                ),
            )
            return cursor.rowcount > 0

    def load_edge_spectral_profile_cache(
        self,
        paths: Iterable[str],
    ) -> dict[str, tuple[int, int, EdgeSpectralProfile]]:
        """Return current cached edge spectral profiles with file identity."""
        path_list = list(paths)
        if not path_list:
            return {}
        cache: dict[str, tuple[int, int, EdgeSpectralProfile]] = {}
        with self._connect() as connection:
            for start in range(0, len(path_list), _MAX_QUERY_VARIABLES):
                chunk = path_list[start : start + _MAX_QUERY_VARIABLES]
                placeholders = ",".join("?" * len(chunk))
                query = f"""
                    SELECT path, file_mtime_ns, file_size_bytes, edge_spectral_profile_json
                    FROM tracks
                    WHERE path IN ({placeholders})
                      AND file_mtime_ns IS NOT NULL
                      AND file_size_bytes IS NOT NULL
                      AND edge_spectral_profile_json IS NOT NULL
                """
                for row in connection.execute(query, chunk):
                    profile = _deserialize_edge_spectral_profile(row["edge_spectral_profile_json"], path=row["path"])
                    if profile is not None and profile.analysis_version == CURRENT_EDGE_ANALYSIS_VERSION:
                        cache[row["path"]] = (row["file_mtime_ns"], row["file_size_bytes"], profile)
        return cache

    def update_tonal_profile(self, path: str, profile: TonalProfile) -> bool:
        """Persist a tonal interval profile and refresh its file identity."""
        mtime_ns: int | None = None
        size_bytes: int | None = None
        try:
            stat = Path(path).stat()
            mtime_ns = stat.st_mtime_ns
            size_bytes = stat.st_size
        except OSError:
            pass
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tracks
                SET spectral_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN spectral_profile_json
                        ELSE NULL
                    END,
                    danceability_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN danceability_profile_json
                        ELSE NULL
                    END,
                    edge_spectral_profile_json = CASE
                        WHEN ? IS NOT NULL
                             AND ? IS NOT NULL
                             AND file_mtime_ns = ?
                             AND file_size_bytes = ?
                            THEN edge_spectral_profile_json
                        ELSE NULL
                    END,
                    tonal_profile_json = ?,
                    file_mtime_ns = ?,
                    file_size_bytes = ?
                WHERE path = ?
                """,
                (
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    mtime_ns,
                    size_bytes,
                    _serialize_tonal_profile(profile),
                    mtime_ns,
                    size_bytes,
                    path,
                ),
            )
            return cursor.rowcount > 0

    def load_tonal_profile_cache(
        self,
        paths: Iterable[str],
    ) -> dict[str, tuple[int, int, TonalProfile]]:
        """Return current cached tonal interval profiles with file identity."""
        path_list = list(paths)
        if not path_list:
            return {}
        cache: dict[str, tuple[int, int, TonalProfile]] = {}
        with self._connect() as connection:
            for start in range(0, len(path_list), _MAX_QUERY_VARIABLES):
                chunk = path_list[start : start + _MAX_QUERY_VARIABLES]
                placeholders = ",".join("?" * len(chunk))
                query = f"""
                    SELECT path, file_mtime_ns, file_size_bytes, tonal_profile_json
                    FROM tracks
                    WHERE path IN ({placeholders})
                      AND file_mtime_ns IS NOT NULL
                      AND file_size_bytes IS NOT NULL
                      AND tonal_profile_json IS NOT NULL
                """
                for row in connection.execute(query, chunk):
                    profile = _deserialize_tonal_profile(row["tonal_profile_json"], path=row["path"])
                    if profile is not None and profile.analysis_version == CURRENT_TONAL_VERSION:
                        cache[row["path"]] = (row["file_mtime_ns"], row["file_size_bytes"], profile)
        return cache

    def update_key_estimate(
        self,
        path: str,
        profile: KeyEstimate,
        *,
        expected_file_identity: tuple[int, int] | None = None,
    ) -> bool:
        """Persist one key estimate stamped with the file identity it was made from.

        The estimate carries its own identity, like loudness, so other profile writes
        and rescans never make a stale estimate look current; no other column changes.
        """
        try:
            stat = Path(path).stat()
        except OSError:
            return False
        identity = (stat.st_mtime_ns, stat.st_size)
        if expected_file_identity is not None and identity != expected_file_identity:
            return False
        stamped = profile.model_copy(update={"source_mtime_ns": identity[0], "source_size_bytes": identity[1]})
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE tracks SET key_estimate_json = ? WHERE path = ?",
                (_serialize_key_estimate(stamped), path),
            )
        return cursor.rowcount > 0

    def load_key_estimate_cache(self, paths: Iterable[str]) -> dict[str, tuple[int, int, KeyEstimate]]:
        """Return current key estimates as ``path -> (mtime_ns, size_bytes, estimate)``."""
        path_list = list(paths)
        cache: dict[str, tuple[int, int, KeyEstimate]] = {}
        with self._connect() as connection:
            for start in range(0, len(path_list), _MAX_QUERY_VARIABLES):
                chunk = path_list[start : start + _MAX_QUERY_VARIABLES]
                placeholders = ",".join("?" * len(chunk))
                query = (
                    f"SELECT path, key_estimate_json FROM tracks WHERE path IN ({placeholders}) "
                    "AND key_estimate_json IS NOT NULL"
                )
                for row in connection.execute(query, chunk):
                    profile = _deserialize_key_estimate(row["key_estimate_json"], path=row["path"])
                    if (
                        profile is not None
                        and profile.analysis_version == CURRENT_KEY_ESTIMATE_VERSION
                        and profile.source_mtime_ns is not None
                        and profile.source_size_bytes is not None
                    ):
                        cache[row["path"]] = (profile.source_mtime_ns, profile.source_size_bytes, profile)
        return cache

    def load_scan_file_identities(self, paths: Iterable[str]) -> dict[str, tuple[int | None, int | None]]:
        """Return the last scanned/post-metadata identity for bounded freshness checks."""
        path_list = list(paths)
        result: dict[str, tuple[int | None, int | None]] = {}
        with self._connect() as connection:
            for start in range(0, len(path_list), _MAX_QUERY_VARIABLES):
                chunk = path_list[start : start + _MAX_QUERY_VARIABLES]
                placeholders = ",".join("?" * len(chunk))
                query = f"SELECT path, file_mtime_ns, file_size_bytes FROM tracks WHERE path IN ({placeholders})"
                for row in connection.execute(query, chunk):
                    result[row["path"]] = (row["file_mtime_ns"], row["file_size_bytes"])
        return result

    def load_decode_failures(self) -> dict[str, tuple[tuple[object, ...], dict[str, int]]]:
        """Return path -> (file identity, {stage: failed completion runs}) for the profile marker.

        This is the app's own bookkeeping, never data read from or written to the audio file.
        """
        result: dict[str, tuple[tuple[object, ...], dict[str, int]]] = {}
        with self._connect() as connection:
            for row in connection.execute(
                "SELECT path, stage, file_identity_json, failed_runs FROM profile_decode_failures ORDER BY path, stage"
            ):
                runs = row["failed_runs"]
                try:
                    identity = _identity_from_json(row["file_identity_json"])
                    if type(runs) is not int or runs <= 0:
                        raise ValueError("A failed run count is a positive integer")
                except (TypeError, ValueError, RecursionError):
                    # A malformed row is skipped, never allowed to stop loading the others.
                    LOGGER.warning("Skipping an unreadable profile decode failure row for %s", row["path"])
                    continue
                known, stages = result.get(row["path"], (identity, {}))
                if known != identity:
                    # Rows for one path always share one identity; a mismatch is unreadable state.
                    continue
                result[row["path"]] = (identity, {**stages, row["stage"]: runs})
        return result

    def record_decode_failure(self, path: str, stage: str, identity: tuple[object, ...]) -> int:
        """Count one more failed run of ``stage`` for this file; a different identity starts again."""
        identity_json = json.dumps(identity)
        with self._connect() as connection:
            # A replaced or re-encoded file has a new identity, so every stage count resets.
            connection.execute(
                "DELETE FROM profile_decode_failures WHERE path = ? AND file_identity_json != ?",
                (path, identity_json),
            )
            connection.execute(
                """
                INSERT INTO profile_decode_failures (path, stage, file_identity_json, failed_runs)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(path, stage) DO UPDATE SET failed_runs = failed_runs + 1
                """,
                (path, stage, identity_json),
            )
            row = connection.execute(
                "SELECT failed_runs FROM profile_decode_failures WHERE path = ? AND stage = ?", (path, stage)
            ).fetchone()
        return int(row["failed_runs"])

    def clear_decode_failure(self, path: str, stage: str) -> None:
        """Forget the failure count of ``stage`` once a run found its profile."""
        with self._connect() as connection:
            connection.execute("DELETE FROM profile_decode_failures WHERE path = ? AND stage = ?", (path, stage))

    def refresh_post_metadata_identity(self, path: str) -> bool:
        """Refresh shared identity after a supported-format metadata write without touching profiles.

        This is a post-tag-write boundary only; callers must not use it after replacing audio
        content. The single UPDATE is atomic and leaves every derived profile JSON untouched.
        """
        audio_path = Path(path)
        if audio_path.suffix.casefold() not in _METADATA_REFRESH_SUFFIXES:
            return False
        try:
            stat = audio_path.stat()
        except OSError:
            return False
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE tracks SET file_mtime_ns = ?, file_size_bytes = ? WHERE path = ?",
                (stat.st_mtime_ns, stat.st_size, path),
            )
        return cursor.rowcount > 0

    def update_loudness_profile(self, path: str, profile: LoudnessProfile) -> bool:
        """Persist one caller-stamped loudness result without rescanning metadata."""
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE tracks SET loudness_profile_json = ? WHERE path = ?",
                (_serialize_loudness_profile(profile), path),
            )
        return cursor.rowcount > 0

    def load_loudness_profile_cache(
        self,
        paths: Iterable[str],
        *,
        engine_fingerprint: str,
        force_reanalyze: bool = False,
    ) -> dict[str, LoudnessProfile]:
        """Return current loudness profiles whose own post-write identity still matches disk."""
        path_list = list(paths)
        if force_reanalyze or not path_list:
            return {}
        cache: dict[str, LoudnessProfile] = {}
        with self._connect() as connection:
            for start in range(0, len(path_list), _MAX_QUERY_VARIABLES):
                chunk = path_list[start : start + _MAX_QUERY_VARIABLES]
                placeholders = ",".join("?" * len(chunk))
                query = f"SELECT path, loudness_profile_json FROM tracks WHERE path IN ({placeholders})"
                for row in connection.execute(query, chunk):
                    profile = _deserialize_loudness_profile(row["loudness_profile_json"], path=row["path"])
                    if profile is None or profile.analysis_version != CURRENT_LOUDNESS_VERSION:
                        continue
                    if profile.engine_fingerprint != engine_fingerprint:
                        continue
                    try:
                        stat = Path(row["path"]).stat()
                    except OSError:
                        continue
                    if (profile.source_mtime_ns, profile.source_size_bytes) == (stat.st_mtime_ns, stat.st_size):
                        cache[row["path"]] = profile
        return cache

    def _initialize(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # The copy must exist before the migration writes anything, and a failure
        # in any migration step (including the VACUUM that runs after the DDL
        # transaction commits) has to put the previous file back.
        backup_path = self._backup_before_migration()
        try:
            with self._connect() as connection:
                # SQLite DDL needs an explicit transaction for an all-or-nothing migration.
                connection.execute("BEGIN IMMEDIATE")
                schema_version = connection.execute("PRAGMA user_version").fetchone()[0]
                if schema_version > SCHEMA_VERSION:
                    raise UnsupportedDatabaseVersionError(
                        f"Unsupported database schema version {schema_version}; "
                        f"current application supports {SCHEMA_VERSION}"
                    )
                if schema_version == 0 and self._tracks_table_exists(connection):
                    raise DatabaseSchemaError(
                        "Unversioned database contains an existing tracks table; "
                        "refusing to mark it as schema v1 without an explicit migration"
                    )
                self._ensure_schema(connection)
                needs_raw_metadata_trim = 0 < schema_version < _RAW_METADATA_ALLOWLIST_SCHEMA_VERSION
                if needs_raw_metadata_trim:
                    self._trim_legacy_raw_metadata(connection)
                if schema_version < SCHEMA_VERSION:
                    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            if needs_raw_metadata_trim:
                self._reclaim_free_pages()
        except DatabaseSchemaError:
            # Refusals describe the state they found and must leave it untouched.
            raise
        except BaseException:
            if backup_path is not None:
                try:
                    self._restore_backup(backup_path)
                except Exception:
                    LOGGER.exception(
                        "Schema migration failed and %s could not be restored from %s",
                        self.db_path,
                        backup_path,
                    )
            raise

    def _backup_before_migration(self) -> Path | None:
        """Copy an older database before the migration touches it.

        Returns the copy's path, or ``None`` when there is nothing to copy: a new
        file, an empty file or a database already at ``SCHEMA_VERSION``.
        """
        if not self.db_path.exists():
            return None
        previous_version = _database_user_version(self.db_path)
        if not 0 < previous_version < SCHEMA_VERSION:
            return None
        backup_path = self.db_path.with_name(f"{self.db_path.name}.schema-v{previous_version}.bak")
        # Scratch name stays beside the database so the final rename is atomic.
        temporary = self.db_path.with_name(f".{self.db_path.name}.{uuid4().hex}.backup")
        try:
            _copy_database(self.db_path, temporary)
            copied_version = _database_user_version(temporary)
            if copied_version != previous_version:
                raise DatabaseBackupError(
                    f"Copy of {self.db_path} reports schema version {copied_version}, expected {previous_version}"
                )
            os.replace(temporary, backup_path)
        except DatabaseBackupError:
            _discard(temporary)
            raise
        except (OSError, sqlite3.Error) as error:
            _discard(temporary)
            raise DatabaseBackupError(
                f"Could not copy {self.db_path} before migrating from schema version "
                f"{previous_version} to {SCHEMA_VERSION}: {error}"
            ) from error
        LOGGER.info(
            "Backed up %s (schema v%s) to %s before migrating to v%s",
            self.db_path,
            previous_version,
            backup_path,
            SCHEMA_VERSION,
        )
        self._prune_schema_backups(keep=backup_path)
        return backup_path

    def _restore_backup(self, backup_path: Path) -> None:
        """Put the pre-migration copy back, atomically for the database path."""
        LOGGER.warning("Restoring %s from %s after a failed schema migration", self.db_path, backup_path)
        temporary = self.db_path.with_name(f".{self.db_path.name}.{uuid4().hex}.restore")
        _discard(temporary)
        try:
            _copy_database(backup_path, temporary)
            with open(temporary, "rb") as handle:
                os.fsync(handle.fileno())
            os.replace(temporary, self.db_path)
            # A journal left by the failed migration describes discarded bytes,
            # so replaying it against the restored file would corrupt it.
            _discard(self.db_path.with_name(self.db_path.name + "-journal"))
            _sync_directory(self.db_path.parent)
        finally:
            _discard(temporary)

    def _prune_schema_backups(self, keep: Path) -> None:
        """Drop the oldest copies, never the backup this migration just wrote."""
        candidates = [
            path for path in self.db_path.parent.glob(f"{self.db_path.name}.schema-v*.bak") if path.name != keep.name
        ]
        candidates.sort(key=_modified_ns, reverse=True)
        for stale in candidates[_SCHEMA_BACKUP_KEEP - 1 :]:
            LOGGER.info("Dropping old database backup %s", stale)
            _discard(stale)

    @staticmethod
    def _trim_legacy_raw_metadata(connection: sqlite3.Connection) -> None:
        """Drop tag keys the parser never reads from already-persisted rows.

        Schema v4 stopped writing them (see library/scan_service.py), but existing
        databases still carry them: 261 MB of 269 MB on a real 10,392-track library,
        dominated by Serato overviews and Mixed In Key beatgrids. Trimming here makes
        an upgraded database equivalent to a freshly scanned one.
        """
        updates: list[tuple[str, str]] = []
        for path, raw_json in connection.execute("SELECT path, raw_metadata_json FROM tracks"):
            try:
                raw = json.loads(raw_json)
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(raw, dict):
                continue
            trimmed = {key: value for key, value in raw.items() if key.casefold() in PARSED_TAG_KEYS}
            if len(trimmed) != len(raw):
                updates.append((json.dumps(trimmed, sort_keys=True), path))
        connection.executemany("UPDATE tracks SET raw_metadata_json = ? WHERE path = ?", updates)

    def _reclaim_free_pages(self) -> None:
        """VACUUM so the trimmed payload is returned to the filesystem.

        Must run outside the migration transaction; without it SQLite keeps the
        freed pages and the file never shrinks.
        """
        with self._connect() as connection:
            connection.execute("VACUUM")

    @staticmethod
    def _tracks_table_exists(connection: sqlite3.Connection) -> bool:
        row = connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tracks'").fetchone()
        return row is not None

    @staticmethod
    def _ensure_schema(connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tracks (
                path TEXT PRIMARY KEY,
                title TEXT,
                artist TEXT,
                bpm REAL,
                camelot_key TEXT,
                energy_level INTEGER,
                energy_in INTEGER,
                energy_out INTEGER,
                energy_peak INTEGER,
                duration REAL,
                audio_format TEXT,
                audio_codec TEXT,
                bitrate_kbps REAL,
                bitrate_mode TEXT,
                genre TEXT,
                release_year INTEGER,
                tags_json TEXT NOT NULL DEFAULT '[]',
                metadata_status TEXT NOT NULL CHECK(metadata_status IN ('complete', 'incomplete')),
                missing_required_fields_json TEXT NOT NULL DEFAULT '[]',
                source_fields_json TEXT NOT NULL DEFAULT '{}',
                raw_metadata_json TEXT NOT NULL DEFAULT '{}',
                audio_md5 TEXT,
                spectral_profile_json TEXT,
                danceability_profile_json TEXT,
                edge_spectral_profile_json TEXT,
                tonal_profile_json TEXT,
                loudness_profile_json TEXT,
                file_mtime_ns INTEGER,
                file_size_bytes INTEGER
            )
            """
        )
        # Additive migration keeps legacy track identities, metadata and ordering.
        columns = {row[1] for row in connection.execute("PRAGMA table_info(tracks)")}
        for column, kind in (
            ("audio_format", "TEXT"),
            ("audio_codec", "TEXT"),
            ("bitrate_kbps", "REAL"),
            ("bitrate_mode", "TEXT"),
            # v8: Serato beatgrid facts. Old rows read as fixed tempo with no
            # grid until the next scan re-reads their tags.
            ("tempo_variable", "INTEGER NOT NULL DEFAULT 0"),
            ("tempo_marker_count", "INTEGER"),
            ("serato_bpm", "REAL"),
            # v9: essentia key estimate. Old rows read as not analysed, never doubtful.
            ("key_estimate_json", "TEXT"),
        ):
            if column not in columns:
                connection.execute(f"ALTER TABLE tracks ADD COLUMN {column} {kind}")
        # Gracefully add columns introduced after the initial schema
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN duration REAL")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN energy_in INTEGER")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN energy_out INTEGER")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN energy_peak INTEGER")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN spectral_profile_json TEXT")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN danceability_profile_json TEXT")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN edge_spectral_profile_json TEXT")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN tonal_profile_json TEXT")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN loudness_profile_json TEXT")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN file_mtime_ns INTEGER")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN file_size_bytes INTEGER")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN audio_md5 TEXT")
        with contextlib.suppress(sqlite3.OperationalError):
            connection.execute("ALTER TABLE tracks ADD COLUMN release_year INTEGER")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_tracks_metadata_status ON tracks (metadata_status)")
        # Additive and idempotent: the «no se pueden analizar» marker of profile completion.
        # It needs no schema version bump; an older app ignores the extra table.
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS profile_decode_failures (
                path TEXT NOT NULL,
                stage TEXT NOT NULL,
                file_identity_json TEXT NOT NULL,
                failed_runs INTEGER NOT NULL CHECK(failed_runs > 0),
                PRIMARY KEY (path, stage)
            )
            """
        )

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:
        return database_connection(self.db_path)

    @staticmethod
    def _record_to_row(record: TrackRecord) -> tuple[Any, ...]:
        mtime_ns: int | None = None
        size_bytes: int | None = None
        try:
            stat = Path(record.path).stat()
            mtime_ns = stat.st_mtime_ns
            size_bytes = stat.st_size
        except OSError:
            pass
        return (
            record.path,
            record.title,
            record.artist,
            record.bpm,
            record.camelot_key,
            record.energy_level,
            record.energy_in,
            record.energy_out,
            record.energy_peak,
            record.duration,
            record.genre,
            record.release_year,
            json.dumps(record.tags, sort_keys=True),
            record.metadata_status,
            json.dumps(record.missing_required_fields, sort_keys=True),
            json.dumps(record.source_fields, sort_keys=True),
            json.dumps(record.raw_metadata, sort_keys=True),
            record.audio_md5,
            _serialize_profile(record.spectral_profile),
            _serialize_danceability_profile(record.danceability_profile),
            _serialize_edge_spectral_profile(record.edge_spectral_profile),
            _serialize_tonal_profile(record.tonal_profile),
            _serialize_loudness_profile(record.loudness_profile),
            mtime_ns,
            size_bytes,
            record.audio_format,
            record.audio_codec,
            record.bitrate_kbps,
            record.bitrate_mode,
            int(record.tempo_variable),
            record.tempo_marker_count,
            record.serato_bpm,
        )

    @staticmethod
    def _row_to_record(row: sqlite3.Row | Mapping[str, Any]) -> TrackRecord:
        return TrackRecord(
            path=row["path"],
            audio_format=row["audio_format"],
            audio_codec=row["audio_codec"],
            bitrate_kbps=row["bitrate_kbps"],
            bitrate_mode=row["bitrate_mode"],
            title=row["title"],
            artist=row["artist"],
            bpm=row["bpm"],
            camelot_key=row["camelot_key"],
            energy_level=row["energy_level"],
            energy_in=row["energy_in"],
            energy_out=row["energy_out"],
            energy_peak=row["energy_peak"],
            duration=row["duration"],
            genre=row["genre"],
            release_year=row["release_year"],
            **_tempo_fields(row),
            tags=json.loads(row["tags_json"]),
            metadata_status=row["metadata_status"],
            missing_required_fields=json.loads(row["missing_required_fields_json"]),
            source_fields=json.loads(row["source_fields_json"]),
            raw_metadata=json.loads(row["raw_metadata_json"]),
            audio_md5=row["audio_md5"],
            spectral_profile=_deserialize_profile(row["spectral_profile_json"], path=row["path"]),
            danceability_profile=_deserialize_danceability_profile(row["danceability_profile_json"], path=row["path"]),
            edge_spectral_profile=_deserialize_edge_spectral_profile(
                row["edge_spectral_profile_json"], path=row["path"]
            ),
            loudness_profile=_deserialize_loudness_profile(row["loudness_profile_json"], path=row["path"]),
            tonal_profile=_deserialize_tonal_profile(row["tonal_profile_json"], path=row["path"]),
            key_estimate=_deserialize_key_estimate(row["key_estimate_json"], path=row["path"]),
        )

    @staticmethod
    def _display_row_to_record(row: sqlite3.Row) -> TrackRecord:
        return TrackRecord(
            path=row["path"],
            audio_format=row["audio_format"],
            audio_codec=row["audio_codec"],
            bitrate_kbps=row["bitrate_kbps"],
            bitrate_mode=row["bitrate_mode"],
            title=row["title"],
            artist=row["artist"],
            bpm=row["bpm"],
            camelot_key=row["camelot_key"],
            energy_level=row["energy_level"],
            energy_in=row["energy_in"],
            energy_out=row["energy_out"],
            energy_peak=row["energy_peak"],
            duration=row["duration"],
            genre=row["genre"],
            release_year=row["release_year"],
            **_tempo_fields(row),
            tags=json.loads(row["tags_json"]),
            metadata_status=row["metadata_status"],
            missing_required_fields=json.loads(row["missing_required_fields_json"]),
            audio_md5=row["audio_md5"],
            spectral_profile=_deserialize_profile(row["spectral_profile_json"], path=row["path"]),
            danceability_profile=_deserialize_danceability_profile(row["danceability_profile_json"], path=row["path"]),
            edge_spectral_profile=_deserialize_edge_spectral_profile(
                row["edge_spectral_profile_json"], path=row["path"]
            ),
            tonal_profile=_deserialize_tonal_profile(row["tonal_profile_json"], path=row["path"]),
            loudness_profile=_deserialize_current_loudness_profile(
                row["loudness_profile_json"],
                path=row["path"],
                source_mtime_ns=row["file_mtime_ns"],
                source_size_bytes=row["file_size_bytes"],
            ),
            key_estimate=_deserialize_key_estimate(row["key_estimate_json"], path=row["path"]),
        )


def _identity_from_json(value: str) -> tuple[object, ...]:
    """Rebuild the nested-tuple file identity that JSON stored as nested lists."""

    def freeze(item: object) -> object:
        return tuple(freeze(part) for part in item) if isinstance(item, list) else item

    identity = freeze(json.loads(value))
    if not isinstance(identity, tuple):
        raise ValueError("A file identity is a list")
    return identity


def _tempo_fields(row: sqlite3.Row | Mapping[str, Any]) -> dict[str, Any]:
    return {
        "tempo_variable": bool(row["tempo_variable"]),
        "tempo_marker_count": row["tempo_marker_count"],
        "serato_bpm": row["serato_bpm"],
    }


def _serialize_profile(profile: SpectralProfile | None) -> str | None:
    if profile is None:
        return None
    return profile.model_dump_json()


def _log_unreadable_profile(label: str, *, path: str | None, exc: Exception) -> None:
    """Report a stored profile the repository had to discard.

    A degraded read is tolerable, but it must not be invisible: without this line a corrupt
    row and a track that was never analysed look identical to the operator.
    """
    LOGGER.warning("Discarding unreadable %s for %s: %s", label, path or "<unknown track>", exc)


def _deserialize_profile(value: str | None, *, path: str | None = None) -> SpectralProfile | None:
    if value is None:
        return None
    try:
        profile_data = json.loads(value)
        profile_data["dominant_color"] = dominant_color_for_ratios(
            profile_data["red_ratio"],
            profile_data["green_ratio"],
            profile_data["blue_ratio"],
        )
        return SpectralProfile.model_validate(profile_data)
    except Exception as exc:
        _log_unreadable_profile("spectral profile", path=path, exc=exc)
        return None


def _serialize_danceability_profile(profile: DanceabilityProfile | None) -> str | None:
    if profile is None:
        return None
    return profile.model_dump_json()


def _deserialize_danceability_profile(value: str | None, *, path: str | None = None) -> DanceabilityProfile | None:
    if value is None:
        return None
    try:
        return DanceabilityProfile.model_validate(json.loads(value))
    except Exception as exc:
        _log_unreadable_profile("danceability profile", path=path, exc=exc)
        return None


def _serialize_edge_spectral_profile(profile: EdgeSpectralProfile | None) -> str | None:
    if profile is None:
        return None
    return profile.model_dump_json()


def _deserialize_edge_spectral_profile(value: str | None, *, path: str | None = None) -> EdgeSpectralProfile | None:
    if value is None:
        return None
    try:
        return EdgeSpectralProfile.model_validate(json.loads(value))
    except Exception as exc:
        _log_unreadable_profile("edge spectral profile", path=path, exc=exc)
        return None


def _serialize_tonal_profile(profile: TonalProfile | None) -> str | None:
    if profile is None:
        return None
    return profile.model_dump_json()


def _deserialize_tonal_profile(value: str | None, *, path: str | None = None) -> TonalProfile | None:
    if value is None:
        return None
    try:
        return TonalProfile.model_validate(json.loads(value))
    except Exception as exc:
        _log_unreadable_profile("tonal profile", path=path, exc=exc)
        return None


def _serialize_key_estimate(profile: KeyEstimate | None) -> str | None:
    return profile.model_dump_json() if profile is not None else None


def _deserialize_key_estimate(value: str | None, *, path: str | None = None) -> KeyEstimate | None:
    if value is None:
        return None
    try:
        return KeyEstimate.model_validate_json(value)
    except Exception as exc:
        _log_unreadable_profile("key estimate", path=path, exc=exc)
        return None


def _serialize_loudness_profile(profile: LoudnessProfile | None) -> str | None:
    return profile.model_dump_json() if profile is not None else None


def _deserialize_loudness_profile(value: str | None, *, path: str | None = None) -> LoudnessProfile | None:
    if value is None:
        return None
    try:
        return LoudnessProfile.model_validate_json(value)
    except Exception as exc:
        _log_unreadable_profile("loudness profile", path=path, exc=exc)
        return None


def _deserialize_current_loudness_profile(
    value: str | None,
    *,
    path: str | None = None,
    source_mtime_ns: int | None,
    source_size_bytes: int | None,
) -> LoudnessProfile | None:
    profile = _deserialize_loudness_profile(value, path=path)
    if profile is None:
        return None
    if (profile.source_mtime_ns, profile.source_size_bytes) != (source_mtime_ns, source_size_bytes):
        return None
    return profile
