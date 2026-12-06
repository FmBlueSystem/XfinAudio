# XfinAudio 2.53.0 Release Notes

Date: 2026-12-06

## Summary

2.53.0 is an **unreleased beta/source candidate** built on 2.52.0. It adds one
change to the Serato export:

- **An exported list that is not saved in XfinAudio says so once.** A set
  exported to Serato straight from the review screen, without saving it first,
  carries the notice «Esta lista no está guardada en XfinAudio» in its export
  receipt. A saved playlist's receipt shows no notice.

No schema change: **no rescan and no profile run are needed** after updating.

## The unsaved-list notice

- MixExport reads Serato crates, never XfinAudio's memory. A reviewed set
  that was never saved exists only in the current review, so its receipt says
  so.
- The core adds the notice only when the export source is the review
  (`"kind": "review"`). The receipt carries it as `notices`, a list with the
  single line «Esta lista no está guardada en XfinAudio». An export of a saved
  playlist (`"kind": "saved"`) has no `notices` at all.
- **Quick export** (one **Exportar a Serato** click): the line is appended
  once to the notice detail, after the file, destination, track count and any
  parent crates created.
- **Opciones de exportación**: the receipt shows the line once, as its own
  paragraph, after the file, destination, track count and backup lines.
- The notice is information only. It does not block, change or delay the
  write, and nothing is saved on the DJ's behalf.

## How it was verified

- New tests: `tests/test_serato_unsaved_notice.py` (exporting the unsaved
  review returns exactly one notice, a saved set returns none and is still
  validated), plus one renderer test each in
  `desktop-electron/tests/serato-quick-export.test.mjs` and
  `desktop-electron/tests/serato-export-view.test.mjs` (the notice appears
  exactly once for an unsaved list and not at all for a saved one).
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.53.0**.

## Known limitations

- The notice names the situation; it does not offer a save action from the
  receipt. Save the set from the review screen to keep it in XfinAudio.
- The 2.53.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
