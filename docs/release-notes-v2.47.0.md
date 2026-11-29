# XfinAudio 2.47.0 Release Notes

Date: 2026-11-29

## Summary

2.47.0 is an **unreleased beta/source candidate** built on 2.46.0. It follows
more findings from testing a full set-preparation cycle, this time about lists
that came out flat or quietly drifted:

- **The energy arc now spans at least 3 steps**, so when the candidates only
  sit at E7–E8 one energy step no longer outweighs a key clash.
- **Three new review checks** name key clashes, a BPM range over 15 % after
  octave folding, and tracks over 12:00.
- **Advisory checks never block** the export or Live guidance.
- **Each variant card shows its own notice count**, and the review headline
  counts each warning once.

No schema change: **no rescan and no profile run are needed** after updating.

## Energy arc: a minimum span of 3 steps

Before this version, the energy arc was laid over the energies the candidates
actually had. When those were only E7 and E8, that single step carried the
whole arc bonus, so staying one level higher outweighed a key clash and a
«Máxima energía» list chained clashes to reach E8.

The normalisation reduces the arc bonus for narrow energy ranges: one level is
now worth at most a third of the arc's weight, so one energy step no longer
outweighs a key clash. «Máxima energía» (`peak_time`) is still a sustained high
plateau: it stays high from the start and does not build up to a peak.

What changed:

- The arc is normalised over **at least 3 energy levels**. A narrower range is
  widened: the build, warm-up, peak-time and harmonic-journey shapes keep their top
  at the highest energy, and the other shapes keep the range's midpoint.
- A range that already spans 3 steps or more is used as it is.

Effect on the real library:

- A 1980s list opening with Billie Jean, «Máxima energía», went from an average
  transition score of **0.748 to 0.908**, and from **7 key clashes to 1**.
- Lists from libraries with a wide energy range are **unchanged**.

## New review checks

All three are **needs_review and never block** the export.

- **«Compatibilidad armónica»** names each pair of neighbour tracks whose keys
  do not combine, for example «Billie Jean (8A) → Thriller (3B)». At most five
  pairs are named; the rest are counted as «N más». When one of the keys is
  doubtful, the text says the mix may work after all.
- **«Rango de BPM»** warns when the slowest and fastest tempos of the list are
  **more than 15 %** apart, even when every neighbour step is small: a list that
  walks from 115,7 to 149,8 BPM reads «El BPM se aleja un 29 % a lo largo del
  set (de 115,7 a 149,8)». Half, double and quarter tempos are first **folded to
  the octave nearest the list's median tempo**, so a 62 BPM half-time track in a
  124 BPM set does not count as drift.
- **«Pistas muy largas»** names every track **over 12:00** in a list of
  shorter tracks, for example an 18:09 medley in a set of 5- and 6-minute mixes.
  A list made of long mixes (median over 12:00) stays quiet.

Every number in these messages uses the decimal comma. The percentage never
rounds onto the limit («15,0001 %», not «15 %»), and the BPM range shows enough
decimals to agree with it («de 100,0000 a 115,0001», not «de 100,0 a 115,0»).
A length just over 12:00 shows its tenths («12:00,4»).

## Advisory checks and Live guidance

- The advisory checks — «Compatibilidad armónica», «Rango de BPM», «Pistas muy
  largas» and «Duración de las pistas» — describe the shape of a set, not a
  fault. They **never block the export and never refuse Live guidance**.
- **Every other check must still be ready** for Live guidance to open. A notice
  from any other check, such as «Continuidad de energía», still refuses Live
  with «Resolve all readiness warnings before starting Live guidance».
- Live guidance checks this both on the review and on the set it reloads before
  opening, so a non-advisory notice in either one refuses it.

## Notice counts

- **Each variant card counts its own notices.** Before this version, the cards
  could show fewer notices than the review of that variant. Each variant
  summary now carries an additive `readinessReviewCount`, and a stored review
  without it still loads.
- **The headline counts each warning once.** A list-level warning such as
  «Cambios espectrales» was counted on its own and again inside «Avisos de
  transición». «Avisos de transición» now adds to the headline only when at
  least one transition has a warning of its own.

## How it was verified

- Python: **full suite 4158 passed**; `ruff check`, `ruff format --check` and
  `pyright` clean.
- Desktop: `npm test` in `desktop-electron` passes (1184 tests, 1170 passed,
  14 skipped locally).
- Focused tests: `tests/test_t10_advisory_live_and_counts.py`,
  `tests/test_t10_verifier_probes.py`, `tests/test_readiness_key_clash_drift.py`
  and the Electron tests `review-facts.test.mjs`,
  `generated-review-view.test.mjs` and `renderer.review-prep-app.test.mjs`.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.47.0**.

## Known limitations

- With very few compatible high-energy tracks in the library, a «Máxima
  energía» list can still keep a few key clashes; the new check names them.
- The checks read the library's stored BPM, key, energy and duration; they do
  not analyse the audio.
- The 2.47.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
