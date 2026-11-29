# XfinAudio 2.50.0 Release Notes

Date: 2026-11-29

## Summary

2.50.0 is an **unreleased beta/source candidate** built on 2.49.0. It makes the
profiles area remember which tracks **no se pueden analizar** after the app
restarts:

- **The marker survives a restart**: a track whose audio could not be decoded
  stays marked as «no se pueden analizar» after the app is closed and opened
  again.
- **`unanalyzableCount` is right immediately** after a restart, instead of
  reading zero until profile completion runs again.
- **Retries are unchanged**: `profiles.complete` still retries each such track
  once.
- **The marker clears itself**: a successful retry, or a changed file, removes
  it.

No schema version change: **no rescan and no profile run are needed** after
updating.

## How the marker is stored

- The marker lives in a new table, `profile_decode_failures`, in the app's own
  `tracks.db`: one row per track and analysis stage, with the file identity it
  failed on and how many runs failed.
- **The table is additive and idempotent**: it is created with
  `CREATE TABLE IF NOT EXISTS`, so opening the database again changes nothing.
- **`user_version` stays 9**. Older versions of the app ignore the extra table.
- A row whose stored file identity no longer matches the file on disk is
  removed, so a changed file is analysed again from scratch.

## Legacy import

- The safe legacy import accepts a source database that has the
  `profile_decode_failures` table, but **never imports its rows**: the marker
  belongs to the machine that recorded it.
- The import still rejects tampered schemas, as before.

## Malformed stored rows

- A stored row that cannot be read (for example an unreadable file identity) is
  **skipped and logged** with a warning; it no longer stops the app from
  starting.

## How it was verified

- Python: **full suite 4248 passed**; `ruff check`, `ruff format --check` and
  `pyright` (0 errors) clean; `uv lock --check` clean.
- Desktop: `npm test` in `desktop-electron` passes (1193 tests, 1179 passed,
  14 skipped locally).
- New tests cover the restart, the immediate `unanalyzableCount`, the single
  retry, clearing on success and on a changed file, the idempotent migration,
  the legacy-import allowlist and the skipped malformed row
  (`tests/test_headless_profiles_status.py`,
  `tests/test_profile_decode_failure_store.py`).
- **Real-copy check**: on a copy of a real library of **10 390 tracks**, the
  table is created and the live database is unchanged.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.50.0**.

## Known limitations

- The marker is kept per machine; it is not carried over by the legacy import.
- The 2.50.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
