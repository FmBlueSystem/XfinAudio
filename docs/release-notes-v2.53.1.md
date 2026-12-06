# XfinAudio 2.53.1 Release Notes

Date: 2026-12-06

## Summary

2.53.1 is an **unreleased beta/source candidate** built on 2.53.0. It adds one
packaging fix:

- **Local packaging accepts a real passing gate report again.** The local
  macOS and Linux packaging lanes now take their list of required release
  gates from `scripts/release_gate_check.py`, the runner that produces the
  report. The «PyInstaller check-only» gate, removed together with the Qt
  application, no longer blocks packaging.

No app behavior change and no schema change: **no rescan and no profile run
are needed** after updating.

## The required release gates

- `packaging/linux/build.py` used to keep its own copy of the gate names. That
  copy still listed «PyInstaller check-only» after the runner stopped
  reporting it, so every real report from `release_gate_check.py --run` was
  rejected as incomplete.
- The required gates are now read from the runner itself
  (`build_listed_gates()` in `scripts/release_gate_check.py`). There is one
  list; packaging cannot drift from what the runner reports. `packaging/macos/build.py`
  uses the same list through `validate_gate`.
- `validate_gate` stays strict: it still rejects a report with a missing or
  failed gate, a non-zero return code, a source seal that does not match the
  packaged source, or a report produced without `--run`.

## How it was verified

- New tests: `tests/test_packaging_required_gates.py` (the required gates equal
  the runner's gates, a report with exactly those gates is accepted, and a
  report missing any one gate, with a failed gate, a non-zero return code, a
  mismatched source seal or in check-only mode is rejected).
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.53.1**.

## Known limitations

- The change affects only local packaging validation; the running app is the
  same as 2.53.0.
- The 2.53.1 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
