# Duplicate detection in generated playlists

The DJ readiness report flags likely repeated tracks as a review warning
(`needs_review`, never `blocked`). The rule lives in
`src/xfinaudio/quality/duplicate_tracks.py` (`find_duplicate_groups`) and is
read-only: it never changes tags or files. Pairs that match are joined into
groups, so a chain of matches makes one group.

## Rule A — same song (`misma-canción`)

Two tracks are the same song when their **titles are equal** and their
**artists match** after normalisation.

Title normalisation (shared with the candidate pool,
`library/duplicate_grouping.py::playlist_duplicate_group_key`):

- every `(...)` and `[...]` group is removed: `(kwikMIX by Paul Goodyear)`,
  `(Mix by Jim Thias)`, `[DJ Edit]`, `(Extended Version)`, `(Clean)`,
  `(2019 Remaster)`;
- trailing version markers without brackets are removed (`Quick Edit`,
  `Kwikmix By …`, `Mix by …`, `Radio Edit`, `Extended Mix`, …);
- accents, case and punctuation are folded.

On top of that, the playlist check folds a title written twice into one copy:
`Powerless (Say What You Want) (Mix by Jim Thias) Powerless (Say What You Want)`
becomes `powerless`, like `Powerless (Say What You Want)`.

Titles are never compared fuzzily, so two different songs of the same artist
(«Like a Prayer» and «Like a Virgin») never merge.

Artist normalisation and comparison:

- a featured guest is dropped (`feat.`, `ft.`, `featuring`, `f.`);
- accents, case and punctuation are folded, and one leading article is dropped
  (`The Village People` = `Village People`);
- `&` disappears as punctuation, and the connector words `and` and `y` are
  ignored, so `Earth, Wind & Fire` = `Earth Wind and Fire`;
- the names may then differ by a small Levenshtein edit distance, measured on
  the shorter normalised name (spaces included):

  | Shorter name length | Allowed edits | Example |
  |---|---|---|
  | under 6 characters | 0 (exact) | `Toto` ≠ `Tito` |
  | 6 to 11 characters | 1 | `cafe tacvba` = `cafe tacuba` |
  | 12 characters or more | 2 | `ray partker jr` = `ray parker jr` |

A same title by a clearly different artist (a cover, such as «Hello» by Adele
and by Lionel Richie) stays separate, because those names are far more than two
edits apart.

## Rule B — same recording with a damaged title (`grabación-duplicada`)

Artists match as in rule A, one normalised title contains the other (at least
3 characters), durations differ by at most 2 s and BPM by at most 0.5 %
(half-time notation folds). Example: `9 To 5 [DJ Edit]` and `To 5 (DJ Edit)` by
Dolly Parton. Rule B needs both a duration and a BPM.

## Scope

Generation uses the same repeat rule as the warning, so a fresh list never
starts out flagged. `quality/duplicate_tracks.py` exposes the rule once:
`tracks_repeat` (one pair), `RepeatIndex` (which already-seen tracks a new track
repeats) and `repeated_track_groups` (groups over a whole list). They use rules A
and B exactly as above:

- the candidate pool (`candidate_pool.dedupe_recommendation_duplicates`)
  keeps one representative per repeat group, so the optimizer never sees two
  versions of one song;
- growing the list (`review.extend`) and fitting it to a period
  (`review.fit_period`) skip any candidate the `RepeatIndex` of the list
  flags. They keep every track already in the list, so repeats a list held
  before (for example one made before 2.48.0) stay until «Resolver repetidos»
  clears them;
- the replacement candidates (`review.candidates`, «Resolver repetidos») never
  offer a repeat of a track still in the list.

`RepeatIndex` compares a track only with tracks that share its folded title
(rule A), or that sit in the nearby duration and tempo cells (rule B, with
the BPM on an octave circle so half time folds). The answer is the same as
checking every pair, but grouping the whole library stays well under a second.

`playlist_duplicate_group_key` stays exact. It is the base key that both rules
build on. The Library screen's display filter (`duplicate_group_key`) is
unchanged and still shows every version the library holds.

## Replacing repeats in «Revisar y exportar»

The review table marks every row of a repeat group with a «Repetida» badge,
using the same rules as the warning (`duplicateGroups` in the review payload,
1-based positions). Each marked row that the set controls do not protect has a
«Reemplazar» action.

- **«Reemplazar»** opens a compact panel with up to three candidates
  (`review.candidates`). Each shows BPM · key · energy · duration, a listen
  button that uses the preview player, and the change it would make, for
  example «Sale X → Entra Y · Transiciones 7→8: 0,95 → 0,90 · 8→9: 0,93 → 0,91
  · se quita 1 repetido». Only the two transitions around the row change.
  The ranking is the same as the single-replacement edit
  (`ranked_replacements`, first entry = what `review.compare` offers). A
  candidate that would be another version of a track still in the list is never
  offered. Opening the panel applies nothing; «Usar» applies the chosen track
  through `review.swap` as one undo step. The «Reemplazar» button of the
  «Ajustar una pista» selector opens the same panel; «Subir», «Bajar»,
  «Posición» and «Retirar y completar» work as before.
- **«Resolver repetidos»** on the «Pistas repetidas» warning
  (`review.resolve_duplicates`) keeps the first member of each group (or its
  protected member) and replaces every other member with its best candidate,
  all as **one** edit. «Deshacer» restores the list with its repeats. A member
  that is protected or has no eligible candidate stays and is reported in
  `duplicates.kept`. A list without repeats is refused with `no_duplicates`.

While candidates, a comparison or the resolution run, the review shows a
loading line («Buscando reemplazos…», «Comparando reemplazo local…»). The
preview copy is Spanish: «Solo es una vista previa; todavía no se ha aplicado
nada.»
