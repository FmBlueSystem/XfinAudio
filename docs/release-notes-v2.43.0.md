# XfinAudio 2.43.0 Release Notes

Date: 2026-11-29

## Summary

2.43.0 is an **unreleased beta/source candidate** built on 2.42.0. It brings
four small, separate fixes found while testing a full set-preparation cycle:

- **Repeats are caught with artist typos and doubled titles** — the playlist
  repeat warning now matches «Ray Partker Jr.» with «Ray Parker Jr.» and a title
  written twice with its single copy.
- **Stored scores use the DJ's spectral cohesion** — a generated list is stored
  with the same scores an edit produces, so scores **may look lower** than
  before and **stay consistent after edits**.
- **Variable-tempo and doubtful-key tracks are counted once** in the
  «Avisos de transición» readiness check.
- **«Máxima energía» and other energy-shaped intents keep the energy range** in
  every prep variant, so the variants no longer come out flat and identical.

No schema change: **no rescan and no profile run are needed** after updating.

## Repeats with artist typos and doubled titles

Before this version, the playlist repeat check compared artists exactly, so a
typo in one tag («Ray Partker Jr.») hid a repeated «Ghostbusters», and a title
written twice in the tag was not recognised as the same song.

What changed:

- **Artists are compared tolerantly**, after the usual folding (featured guest,
  accents, case, punctuation, one leading article, `&`/`and`/`y`), with a small
  Levenshtein edit distance measured on the shorter name: **0 edits** under 6
  characters, **1 edit** from 6 to 11, **2 edits** from 12 up. `Toto` and `Tito`
  stay different; `cafe tacvba` and `cafe tacuba` match.
- **A title written twice is folded into one copy**:
  `Powerless (Say What You Want) (Mix by Jim Thias) Powerless (Say What You Want)`
  matches `Powerless (Say What You Want)`.
- **Titles are never compared fuzzily**, so two different songs by the same
  artist («Like a Prayer» and «Like a Virgin») never merge, and a cover by a
  clearly different artist stays separate.
- The warning is still a review warning (`needs_review`, never `blocked`) and
  read-only. The candidate pool and the Library screen's filter keep their exact
  comparisons.

Details: [docs/duplicate-detection.md](duplicate-detection.md).

## Stored scores use the DJ's spectral cohesion

Generation ordered the list with the DJ's **spectral cohesion** setting, but the
step that trims the list to its track count rescored it with cohesion **0.0**.
The stored scores were therefore inflated, and any later edit, which rescored
with the real setting, appeared to lower transitions the DJ had not touched.

What changed:

- One shared helper builds the scoring configuration and **requires** the
  cohesion, so no path can fall back to 0.0 silently.
- Generation, replace, swap, extend, fit, the saved-list assessment and the
  editor assessment all score with the DJ's setting.
- **Scores may look lower** than in 2.42.0 when spectral cohesion is above 0.
  That is the honest score; it no longer drops after an edit that does not touch
  the transition.
- With **cohesion 0.0 the output is unchanged**, pinned against the previous
  `main` by a golden fixture.

## Variable-tempo and doubtful-key tracks counted once

The «Avisos de transición» readiness check counted warnings per pair, and the
«Tempo variable…» and «Tonalidad dudosa…» warnings are emitted once per side of
a pair, so a track in the middle of the list was counted twice.

What changed:

- Those two warnings are now **counted once per track**.
- The message breaks the total down in Spanish, for example
  «2 aviso(s) de transición, 1 pista(s) con tempo variable y 1 pista(s) con
  tonalidad dudosa requieren revisión del DJ antes de exportar».
- Other transition warnings are counted as before, and the check is still
  `needs_review`, never `blocked`.

## «Máxima energía» keeps the energy range

Each prep variant (safe, balanced, adventurous) re-cut its candidate pool to
25 tracks ranked by similarity to the opening. For an energy-shaped intent such
as **«Máxima energía»**, that dropped the higher-energy tracks, and all variants
came out identical at the opening's level.

What changed:

- Strategies that trace an energy shape (Hora punta / «Máxima energía»,
  Calentamiento, Harmonic Journey, Build) now re-cut each variant's pool with the
  **slot-sized pool** (about 8 candidates per track the set places, between 25
  and 150) and the **same energy spread** as the shared upstream pool, so an E7
  opening can reach compatible E8–E9 tracks.
- Strategies that hold one level (Same Energy, Chill) keep the narrower cut
  ranked by closeness to the opening.
- «Máxima energía» is a **sustained high plateau**: it stays high from the start
  and does not build up to a peak.
- **Plan generation is slower**: about **2.2 s instead of about 0.5 s** on a
  10 000-track library, because each variant now optimises over the larger pool.

## How it was verified

- Python: **full suite 4011 passed**; `ruff` clean; `uv lock --check` clean.
- Each fix has its own focused tests: `tests/test_duplicate_fuzzy_matching.py`,
  `tests/test_score_cohesion_consistency.py` (with the cohesion-0.0 golden),
  `tests/test_readiness_warning_count.py` and `tests/test_variant_energy_pool.py`.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.43.0**.

## Known limitations

- The tolerant artist comparison can still miss a typo larger than the allowed
  edits, and it applies only to the playlist repeat warning.
- Plan generation takes about four times longer than in 2.42.0 on a large
  library.
- The 2.43.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
