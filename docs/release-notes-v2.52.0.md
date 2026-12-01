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
- In that second run **the band comes before the genre filter**: in-genre
  tracks inside the band, then other genres inside the band, then the rest.
  The genre-first order was measured and kept only about a third of the
  narrowing (see the table), so an extension may now report more tracks from
  outside the genre.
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
- The first pass **and its uncharged fallback** always run, so the 2.51.0
  guarantee holds: the key-clash charge never leaves a list short, even with
  the allowance spent. The banded pass and its own fallback start only before
  the allowance runs out. A pass that has already started is not cut short.
- When it runs out, the normal list (or the banded one, when it ran and the
  keep rules prefer it) is kept, and the list carries the warning
  «Generation time budget exhausted; the narrower opening-tempo list was not
  fully tried».
- Prep still checks for an interrupt between its three variants.

## Measured results (real library, read-only copy)

| Case | Before 2.52.0 | 2.52.0 |
|---|---|---|
| Hip-Hop & R&B 1990s, peak, 20 → extend to 50 | 50 tracks, drift 36.5 %, mean 0.739 | 50 tracks, drift 17.3 %, mean 0.770, 16 outside the genre |
| Hip-Hop & R&B 1990s, peak, 15 → extend to 40 | 40 tracks, drift 28.4 %, mean 0.724 | 40 tracks, drift 17.3 %, mean 0.709, 6 outside the genre |
| Hip-Hop & R&B 1990s, peak, 20 → extend to 40 | 40 tracks, drift 26.2 %, mean 0.739 | 40 tracks, drift 17.3 %, mean 0.736, 6 outside the genre |
| Rock 1970s, peak, 20 → extend to 28 | 28 tracks, drift 18.9 %, mean 0.895 | unchanged |
| Rock 1970s, peak, 20 → extend to 50 | 50 tracks, drift 21.7 %, mean 0.896 | 50 tracks, drift 21.2 %, mean 0.905 |
| Billie Jean 1980s, peak, 20 → extend to 28 | 28 tracks, drift 6.1 %, mean 0.876 | unchanged |
| Rock 1970s, 15 → fit to 1985–1989 | 15 tracks, drift 12.2 % (accepted) | unchanged |
| Rock 1970s, 20 → fit to 1985–1989 | 20 tracks, drift 13.1 % (accepted) | unchanged |
| Rock 1970s, peak, 20 → fit to 1985–1989 | 20 tracks, drift 16.2 % | unchanged: no slot has a beatmatchable track inside the band |
| Billie Jean 1980s, peak, Pop & Dance, 20 | 20 tracks, drift 6.1 %, mean 0.871 | unchanged |

- A three-variant prep still takes about 11 s; an extension or a fit takes
  about 4–6 s. No measured generation reached the allowance.
- With the genre-first order instead, the three Hip-Hop extensions ended at
  30.9 %, 23.7 % and 23.7 % (none outside the genre; mean 0.704, 0.669 and
  0.695).
- Where the extension stays above 15 %, the band alone cannot fill the
  requested length, so the full-length list is kept.

## How it was verified

- New tests: `tests/test_edit_tempo_guard.py` (a drifting extension and fit
  are kept inside the band, an accepted one is unchanged, a small pool still
  reaches the requested length) and `tests/test_generation_time_budget.py`
  (an injected clock and a zero allowance bound the passes and keep a valid
  list with the warning; a spent allowance still returns 20 of 20 on the
  real chill-arc pool), plus the verifier's probes in
  `tests/test_generation_time_budget_probes.py`.
- Extending an empty list no longer fails with «min() iterable argument is
  empty»; it grows from its first track.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.52.0**.

## Known limitations

- The allowance is checked between passes, not inside one: a single pass that
  is slow on its own still runs to the end.
- The 2.52.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
