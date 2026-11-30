# XfinAudio 2.51.0 Release Notes

Date: 2026-11-29

## Summary

2.51.0 is an **unreleased beta/source candidate** built on 2.50.0. It changes
how a prepared list is ordered and which tracks it keeps:

- **An opening-tempo guard** narrows the BPM spread of a list that readiness
  would flag for «Rango de BPM», only when doing so costs no tracks or minutes.
- **A key-clash charge** steers the optimizer away from key clashes while an
  energy arc is traced.
- **The charge cannot leave a list short** of the requested track count or
  slot.

No schema change: **no rescan and no profile run are needed** after updating.

## The opening-tempo guard

- The list is always generated normally first. It is returned unchanged unless
  readiness would flag it for **«Rango de BPM»**.
- Only then, for a sized set (a track count or a slot in minutes) with an
  opening track, is a second list generated from tracks held inside a 15 %
  BPM band around the opening's tempo.
- The second list is **kept only if it is not shorter** — same or more tracks,
  same or more known minutes, no more tracks without a known duration — **and
  it has a smaller BPM spread**. Otherwise the normal list is returned.
- With no opening, or no size, nothing changes. Every prep variant follows the
  same rule.

## The key-clash charge

- While an energy arc is traced, a transition between clashing keys costs the
  optimizer extra, so a harmonically compatible track wins whenever the pool
  offers one. A clash is still played when nothing compatible exists.
- The charge is **only used while an arc is traced** and **never appears in
  the displayed scores**: the transition scores you see are unchanged.

## The never-short guarantee

- When the charged search comes up short of the requested count or slot, the
  search runs again without the charge, and **the fuller list wins**.
- A list that fills its slot is kept as it is, so it may hold a slightly
  different number of tracks or minutes above the slot than the uncharged
  search would have given.

## Measured results

- **Real Billie Jean 1980s list**: mean transition score **0.905 → 0.931**,
  key clashes **1 → 0**.
- **582-variant sweep on a real library**: key clashes **1004 → 501**; the
  average mean transition score stays at **0.822 → 0.822**. The trade for
  fewer clashes is that **37 variants lose more than 0.02** in mean transition score; the
  worst goes from **0.874 → 0.806**.
- **Two golden lists were re-pinned** to the new ordering.

## How it was verified

- Python: **full suite 4272 passed**; `ruff check`, `ruff format --check` and
  `pyright` (0 errors) clean; `uv lock --check` clean.
- Desktop: `npm test` in `desktop-electron` passes (1193 tests, 1179 passed,
  14 skipped locally).
- New tests cover the guard's keep rule for track- and minute-sized sets and
  the never-short guarantee on a real, anonymised chill-arc pool for 20, 30
  and 40 minute slots (`tests/test_clash_charge_never_shortens.py`).
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.51.0**.

## Known limitations

- Fewer clashes overall comes at a cost in mean transition score for some variants, as
  measured above.
- The 2.51.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
