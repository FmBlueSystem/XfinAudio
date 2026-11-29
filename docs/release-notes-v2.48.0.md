# XfinAudio 2.48.0 Release Notes

Date: 2026-11-29

## Summary

2.48.0 is an **unreleased beta/source candidate** built on 2.47.0. It follows
more findings from testing a full set-preparation cycle, this time about lists
that still carried a repeat and an era choice that was easy to miss:

- **Generation, extend/fit and replacement candidates avoid the same repeats
  the readiness check flags**, through one shared grouping.
- **`generate_plan` is faster**: about 2.2 s down to about 1.8 s on a
  10 390-track library.
- **The era inputs read as hints**, and the summary names the chosen **época**.
- **A NaN or infinite duration no longer breaks the repeat check.**

No schema change: **no rescan and no profile run are needed** after updating.

## One grouping for repeats

Before this version, the generator, extend/fit and the replacement candidates
used a stricter repeat rule than the readiness check. A list could come out
with Exposé «Tell Me Why» and «Tell Me Why Tell me why (Ultimix)» side by side,
and only the review then flagged them as possible repeats.

The candidate pool, extend/fit, the replacement candidates and the readiness
check now share one grouping, `RepeatIndex` in `quality/duplicate_tracks.py`:

- **The same song**: the same folded title by the same artist, tolerating a
  small typo or a different spelling in longer artist names, and a title
  written twice («Powerless Powerless»).
- **A suspected same recording**: a damaged title contained in the other,
  same artist, duration within the tolerance and BPM within the tolerance,
  half and double time included.

What changed:

- **Generation, extend/fit and replacement never add a track the readiness
  check would flag** as a repeat of one already in the list, so a new list no
  longer pairs «Tell Me Why» and «Tell Me Why Tell me why (Ultimix)».
- **Replacement candidates never offer a repeat** of a track already in the
  list.
- **Extend/fit keeps every track already in the list** and filters only the
  new candidates. A list made before 2.48.0 that already holds two versions of
  one song keeps both after extending; «Resolver repetidos» on the «Pistas
  repetidas» warning clears repeats already in a list.
- **Different songs by one artist are still allowed together.**

## Faster generation

The shared grouping compares a track only with the tracks in its title bucket
and in the nearby duration and tempo cells, never with the whole
library, and gives exactly the same answer as comparing every pair. On a
10 390-track library, `generate_plan` went from **about 2.2 s to about 1.8 s**.

## Era inputs and the summary

- **The empty «Desde» and «Hasta» inputs read as hints**: «Año inicial
  (opcional)» and «Año final (opcional)». Before this version they showed 1980
  and 1989 in grey, which looked like a chosen era.
- **The summary names the chosen época**, labelled like the other parts:
  «Época: 1980–1989», «Época: desde 1980» or «Época: hasta 1989». Without an
  era, the summary says nothing about it.

## Non-finite durations

A track whose stored duration is NaN or infinite made the new grouping raise
an error, which broke generation, the duplicate groups and the readiness
check. Such a duration now **counts as no duration**:

- The suspected-same-recording rule needs a duration, so it **does not apply**
  to that track, exactly as for a track without a duration.
- The same-song rule (title and artist) **still matches** that track.
- Nothing raises.

## How it was verified

- Python: **full suite 4226 passed**; `ruff check`, `ruff format --check` and
  `pyright` clean.
- Desktop: `npm test` in `desktop-electron` passes (1187 tests, 1173 passed,
  14 skipped locally).
- Focused tests: `tests/test_generator_avoids_repeats.py`,
  `tests/test_repeat_index_boundaries.py` (every rule boundary and the
  non-finite durations through `RepeatIndex`, `find_duplicate_groups` and
  `tracks_repeat`), `tests/test_review_extend.py` and the Electron tests
  `prep-guidance.test.mjs` and `renderer.prep-guidance-app.test.mjs`.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.48.0**.

## Known limitations

- The repeat check reads the library's stored title, artist, duration and BPM;
  it does not analyse the audio. Two different recordings with the same title
  and artist count as one song.
- The 2.48.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
