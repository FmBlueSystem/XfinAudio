# HELP-5 Scoring and Sequence Optimizer

HELP-5 adds the first deterministic recommendation core for XfinAudio. It uses scanned `TrackRecord` metadata plus persisted, read-only audio profiles; it does not mutate, render, mix, or export audio.

## Camelot scoring

`xfinaudio.recommendation.camelot` parses Camelot keys from `1A` through `12B` and scores harmonic moves with fixed values:

- same key: `1.0`
- adjacent same-letter wheel move: `0.9`
- relative same-number A/B move: `0.85`
- diagonal fuzzy move: `0.7`
- configured boost rule: `0.8`
- incompatible move: `0.0`

Configured boosts are passed as a collection of `(from_key, to_key)` tuples. Keys are normalized case-insensitively before matching.

## Transition scoring

`xfinaudio.recommendation.scoring.score_transition(left, right, boost_rules=None)` returns a `TransitionScore` with component scores, warnings, and explanations. Controlled boost rules are passed through to harmonic scoring. Default weights are:

- harmonic: `0.40`
- BPM: `0.25`
- energy: `0.25`
- tags: `0.10`
- spectral: `0.10`
- danceability: `0.0` (opt-in)

BPM scoring compares percentage difference using the lower BPM as the denominator:

- `<= 2%`: `1.0`
- `<= 4%`: `0.75`
- `<= 8%`: `0.5`
- otherwise: `0.0`

Energy scoring compares absolute energy difference:

- `<= 1`: `1.0`
- `<= 2`: `0.7`
- `<= 3`: `0.4`
- otherwise: `0.0`

When cue-derived boundary values exist on both sides, energy compares `energy_out(A)` with `energy_in(B)`: the sections that actually touch during a mix. If either boundary value is absent, scoring falls back to the whole-track `energy_level` scalars.

Tag scoring uses normalized Jaccard overlap across `tags` plus `genre`. An unavailable component scores the neutral `NEUTRAL_COMPONENT_SCORE = 0.5` and stays in the denominator. Its weight is not redistributed: redistribution inflated totals for poorly described tracks, so the optimizer systematically preferred the least-documented material. Neutral scoring preserves the intended ordering: clash < unknown < match.

Danceability is measured from the audio as pulse clarity × tempo confidence × a percussive gate. Its default weight is `0.0`, so it is opt-in; `peak_time` and `same_energy` enable it at `0.10`. If either track has no danceability profile, the component is neutral, never a penalty.

BPM comparisons fold exact 2:1 pairs consistently across the scorer, optimizer gate, quality report, candidate pool, and live assistant, so a track read at 84.6 and one read at 169 are treated as compatible rather than as a 100% jump.

Stored BPM values are never rewritten to "fix" a half-time reading. An attempt to do so from the Mixed In Key beatgrid was reverted: in slow material the grid marks the subdivision rather than the beat, so a grid-to-declared ratio of 2.0 does not mean the declared tempo is wrong. Measured over 118 random tracks, every track showing that ratio sat between 80 and 99 declared BPM, where the declared value is the correct one. Folding the comparison, rather than editing the data, handles the ambiguity without risking the canonical field.

Every successful transition also exposes two informative axes:

- `compatibility_score`: harmonic, tags, danceability, and spectral — do these tracks belong in the same set?
- `mixability_score`: BPM and energy handoff — can these tracks be joined?

These axes explain the transition; they do not replace or alter `total_score`. The optimizer still maximizes `total_score`.

Required recommendation metadata is `camelot_key`, `bpm`, and `energy_level`. If either track lacks required metadata or carries an invalid Camelot key, the transition returns `0.0` with warnings. Scoring weights must be non-negative and at least one component must be enabled.

## Sequence optimizer

`xfinaudio.recommendation.optimizer.recommend_sequence(tracks, start_path=None, end_path=None, exact_limit=20, boost_rules=None)` returns a `SequenceRecommendation` containing ordered tracks, transition scores, total score, and optimizer name. Controlled boost rules are used both in pairwise scoring and final transition explanations.

For playlists at or below `exact_limit`, the optimizer uses Held-Karp dynamic programming to maximize the sum of adjacent transition scores. Optional start and end paths constrain the first and last tracks. The implementation stores scores plus predecessor pointers rather than complete path tuples per DP state.

For larger playlists, the optimizer uses deterministic greedy initialization followed by 2-opt local improvement. Ties are resolved by track path so repeated runs return the same order.

While an energy arc is traced, a transition whose harmonic component is `0.0` (a key clash) costs the optimizer an extra `arc_weight + KEY_CLASH_MARGIN` (`2.0` at the default weight). That is more than one slot's arc bonus can differ between two candidates plus the full range of the next transition score, so a harmonically compatible candidate wins whenever the pool offers one. The charge is finite: a clash is still played when nothing compatible exists. Reported transition scores never include it.

The charge may reorder a list, but it cannot leave the list short of what was asked for. A charge this large can steer the arc beam search away from the only paths that finish: a real Rock 80s chill-arc list of 20 came back as its opening alone. So `recommend_playlist` runs the charged search first and keeps it unless it came up short -- below the requested track count or slot duration, carrying a track-count or duration shortfall warning, or reporting an exhausted beam search budget. Only then does it run the same pass again without the charge (`recommend_sequence(..., key_clash_charge=False)`), and the fuller list wins: the uncharged one replaces the charged one when the charged one has fewer tracks or fewer known minutes (an unknown duration counts as zero). A list the charged search fills keeps its single pass without that comparison, so a list that fills its slot may hold a slightly different number of tracks or minutes above the slot than the uncharged list would have.

`recommend_playlist` treats the opening-anchored BPM band as a guard, not a default. It always generates the normal, unbanded list first and returns it unchanged unless readiness would flag that list's «Rango de BPM» (`bpm_band.set_drift` over `MAX_SET_BPM_DRIFT_PERCENT`, the same helper readiness uses). Only then, for a sized set (`target_count` or `target_duration_minutes`) with an opening -- the first manually ordered track, else `start_path` -- does it generate a second list from a pool held inside one 15 % band that contains the opening (`bpm_band.anchored_band`; tempos fold onto the opening's octave, and of the bands that contain the opening the one holding the most candidates wins). The banded list is kept only when it is not shorter -- same or more tracks, same or more known minutes and no more untimed tracks, for a set sized in tracks as much as for a slot in minutes, so neither an unknown duration nor a run of shorter records wins -- and it actually narrows the spread. Each of the two lists goes through the key-clash guard above before they are compared. Otherwise the unbanded list is returned. Every prep variant goes through the same call, so the rule applies per variant. With no opening, or no size, nothing changes.

The extra passes share one time allowance. A `recommend_playlist` call reads the monotonic clock once and sets a single deadline `GENERATION_TIME_BUDGET_SECONDS` (`20` s) ahead. The first pass and its uncharged fallback always run and never read the clock: that fallback is what keeps the guarantee above that the key-clash charge never shortens a list, so a spent allowance cannot leave a list short of its count or slot. The banded pass, and the banded pass's own uncharged fallback, start only before the deadline. Once it has passed, the call returns the unbanded list -- or the banded one, when it ran and the keep rules prefer it -- and adds the warning `Generation time budget exhausted; the narrower opening-tempo list was not fully tried`. A pass already started is not cut short. Prep still checks for an interrupt between its variants.

Growing a list (`review.extend`) and fitting it to a period (`review.fit_period`) keep the same guard. Each edit first runs exactly as before, and a result readiness accepts is returned unchanged. Only when the grown or fitted list would be flagged for «Rango de BPM» is the edit run again with the candidates inside one 15 % band tried first (`bpm_band.anchored_band`, anchored on the first track the edit keeps -- the list's own opening for a growth -- and counting the kept tracks when choosing the band); when the band runs out, the rest of the pool follows as before, so the edit never falls short because of the band. That version wins only when it is no shorter -- as many tracks, no fewer known minutes, no more untimed tracks and, for a fit, as many replaced tracks -- and narrower. The list's existing tracks are never removed. A fit replaces tracks slot by slot between their neighbours, so it follows the tempo the original list already has: it narrows a fit only where a slot offers a beatmatchable track inside the band.

In that second run the band outranks the variant's genre filter: the candidates are tried in-genre inside the band, then outside the genre inside the band, then in-genre, then the rest. This is a deliberate trade-off. Trying the in-genre tracks outside the band before the outside-genre ones inside it was measured on a read-only copy of a real library: extending a Hip-Hop & R&B 1990s peak list of 20 to 50 tracks went from 36.5 % to 17.3 % with the band first (16 tracks from outside the genre) but only to 30.9 % with the genre first (none), and 15 → 40 went from 28.4 % to 17.3 % (6 outside) against 23.7 % (none), with a lower mean transition score (0.669 against 0.709). The genre-first order kept about a third of the narrowing, so the band stays first; the normal run still uses the genre filter first, and the edit reports how many added tracks came from outside it. An empty list grows from its first track, which has no transition to price.

## Non-goals and limitations

- No key detection, general BPM detection, rendering, mixing, exports, Serato integration, or UI surfacing of the informative axes.
- Scores are only as reliable as the scanned metadata and persisted audio profiles.
- The heuristic optimizer for playlists above `exact_limit` is deterministic but not guaranteed globally optimal.
- Exact optimization has exponential memory/time growth and should stay limited to small playlists. Local probe on this machine: 20 complete tracks routed through exact optimization in about 36 seconds, so future UI work should run exact optimization in a background worker with progress/cancel or lower `exact_limit` for interactive use.

## Intro/outro spectral profiles

Each track also carries a profile of its two blendable edges: a 30-second window from the start of the file and one ending at the end. The `spectral_edge` component scores `outro(A)` against `intro(B)` — the same shape as the energy handoff — and belongs to the mixability axis. Unlike the mid-track colour, it is directional: A into B and B into A are different questions and get different scores.

Its default weight is `0.0` and no strategy enables it yet, so it is inert until switched on. A track with no edge profile leaves the component out, which scores neutral.

Windows are fixed rather than cue-aligned. Cue points would locate the musical boundaries more precisely, but their timestamps are not persisted — only `energy_in/out/peak` are derived from them — so using them would need a schema change or a second tag read. Tracks under 65 seconds return no edge profile at all rather than analyzing two overlapping windows.

Those short tracks are *not applicable* for the edge stage, never failed. The duration already stored by the scan decides, so no extra decode is spent on them: the completion run does not queue them for edges, «Completar / reintentar perfiles» does not retry them, and a track with a spectral and a danceability profile counts as complete without an edge profile. The headless `profiles.status` payload reports them in its own `edgeNotApplicableCount`, and both the profiles panel and the library status line name them separately in Spanish — for example «32 no aplican (menos de 65 s)» — only when there is at least one. A tail that is digital silence is reported as silence, with the window that was empty, and never as a decoder failure.

The original mid-track profile is unchanged and still feeds the `spectral` component: one 30-second window at the track's MIDDLE, which is the one region a DJ never mixes through. That is precisely why the edges were added — on Under Pressure the middle reads GREEN while the intro, which is the bass figure alone, reads MIXED.
