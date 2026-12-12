# XfinAudio 2.54.0 Release Notes

Date: 2026-12-11

## Summary

2.54.0 is an **unreleased beta/source candidate** built on 2.53.2. It adds one
feature:

- **The playlist review table shows each track's release year.** A new **AÑO**
  column sits between **PISTA / ARTISTA** and **BPM** on the review screen, the
  table used for both a generated list and an opened saved playlist.

No schema change and no new tag reading: **no rescan and no profile run are
needed** after updating.

## Where the year comes from

- The year is the release year the library already stores per track
  (`tracks.release_year`), read at scan time from the DATE/YEAR tags; only the
  leading four digits of a date such as `1987-05-01` are kept.
- The core already sends it as `year` in every track payload; the review table
  now displays it.
- A track whose year is unknown, or whose tag held a malformed date, shows `—`,
  the same dash the **MEZCLA** column uses for an empty cell.
- The library table keeps its own sortable columns; it does not gain an AÑO
  column in this version.

## How it was verified

- New renderer tests in `desktop-electron/tests/renderer.review-prep-app.test.mjs`:
  the review headers read `# | PISTA / ARTISTA | AÑO | BPM | TONALIDAD | ENERGÍA |
  DURACIÓN | MEZCLA | ESCUCHAR`; a known year shows as `1987`; a missing year,
  a `null` year and a malformed value show `—`; the library table has no AÑO
  column.
- Release metadata: `tests/test_electron_candidate_metadata.py` passes;
  `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.54.0**.

## Known limitations

- Tracks scanned before the library stored release years show `—` until the
  next rescan re-reads their tags.
- The 2.54.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
