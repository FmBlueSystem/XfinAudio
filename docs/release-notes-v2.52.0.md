# XfinAudio 2.52.0 Release Notes

Date: 2026-12-01

## Summary

2.52.0 is an **unreleased beta/source candidate** built on 2.51.0. It closes
two follow-ups of the 2.51.0 opening-tempo guard:

- **Growing a list and fitting it to a period keep the guard.** «Ampliar»
  (`review.extend`) and «Ajustar a época» (`review.fit_period`) no longer
  widen a list's BPM spread past what readiness accepts when a narrower
  result of the same length exists.
- **The generator's extra passes share one time allowance**, so one
  generation can no longer run its banded and uncharged passes without limit.

No schema change: **no rescan and no profile run are needed** after updating.

## Growing and fitting a list

- Each edit first runs exactly as before. A result readiness accepts is
  **returned unchanged**.
- Only when the grown or fitted list would be flagged for **«Rango de BPM»**
  is the edit run again, trying first the candidates inside one 15 % band
  around the list's opening (for a fit, the first track it keeps). When the
  band runs out, the rest of the library follows as before, so the edit never
  falls short because of the band.
- That version is **kept only if it is no shorter** — as many tracks, no fewer
  known minutes, no more tracks without a known duration and, for a fit, as
  many tracks replaced — **and it has a smaller BPM spread**.
- The list's existing tracks are never removed.
- A fit replaces tracks slot by slot between their neighbours, so it follows
  the tempo the original list already has. It narrows a fit only where a slot
  offers a beatmatchable track inside the band.

## One time allowance per generation

- Every pass of one generation (the normal list, the banded list and either
  uncharged fallback) shares **one 20-second allowance**, measured on a
  monotonic clock from the start of the call.
- The first pass always runs. The extra passes start only before the
  allowance runs out. A pass that has already started is not cut short.
- When it runs out, the **fullest list found so far** is kept, chosen by the
  same keep rules, and the list carries the warning «Generation time budget
  exhausted; the fullest list found so far was kept».
- Prep still checks for an interrupt between its three variants.

## Measured results (real library, read-only copy)

| Case | Before 2.52.0 | 2.52.0 |
|---|---|---|
| Hip-Hop & R&B 1990s, peak, 15 → extend to 40 | 40 tracks, drift 28.4 %, mean 0.724 | 40 tracks, drift 17.3 %, mean 0.709 |
| Hip-Hop & R&B 1990s, peak, 20 → extend to 40 | 40 tracks, drift 26.2 %, mean 0.739 | 40 tracks, drift 17.3 %, mean 0.736 |
| Rock 1970s, 15 → fit to 1985–1989 | 15 tracks, drift 12.2 % (accepted) | unchanged |
| Rock 1970s, 20 → fit to 1985–1989 | 20 tracks, drift 13.1 % (accepted) | unchanged |
| Rock 1970s, peak, 20 → fit to 1985–1989 | 20 tracks, drift 16.2 % | unchanged: no slot has a beatmatchable track inside the band |
| Billie Jean 1980s, peak, Pop & Dance, 20 | 20 tracks, drift 6.1 %, mean 0.871 | unchanged |

- A three-variant prep still takes about 11 s; an extension or a fit takes
  about 4 s. No measured generation reached the allowance.
- Where the extension stays above 15 %, the band alone cannot fill the
  requested length, so the full-length list is kept.

## How it was verified

- New tests: `tests/test_edit_tempo_guard.py` (a drifting extension and fit
  are kept inside the band, an accepted one is unchanged, a small pool still
  reaches the requested length) and `tests/test_generation_time_budget.py`
  (an injected clock and a zero allowance bound the passes and keep a valid
  list with the warning).
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.52.0**.

## Known limitations

- The allowance is checked between passes, not inside one: a single pass that
  is slow on its own still runs to the end.
- The 2.52.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
