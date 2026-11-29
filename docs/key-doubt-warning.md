# Doubtful-key warning («Tonalidad dudosa»)

XfinAudio still takes every key from Mixed In Key; that key stays the authoritative one in the library, in exports and in scoring. The essentia estimate below is an **advisory cross-check only**: it never replaces or rewrites the stored key, and no tag in a music file is written.

## Analysis stage (schema v9)

- Analyser: essentia `KeyExtractor` (essentia 2.1b6.dev1389, `__version__` `2.1-beta6-dev`), run twice on the same decode with `profileType="edma"` and `profileType="bgate"`, `sampleRate=44100`, default parameters. The audio is decoded read-only by `MonoLoader` (whole file, 44.1 kHz mono), as in the 2026-11-28 research (`evidencia/investigacion-mejora/tono-bpm/estimate_key.py`). Code: `src/xfinaudio/audio/key_estimate.py`, adapter `EssentiaKeyAnalyzer` in `audio/analyzer.py`.
- Mapping: essentia's `(key, scale)` is converted to Camelot with the research table (minor = A ring, major = B ring; A minor = 8A, C major = 8B).
- Stored per track in `tracks.key_estimate_json`: the `edma` and `bgate` Camelot codes, each with essentia's key strength (0-1, 4 decimals), the analyser name and version (`essentia 2.1-beta6-dev KeyExtractor`), `analysis_version` 1, and the file identity (mtime, size) it was made from. A changed file makes the estimate stale; a tag-only rewrite that keeps the same recording keeps it (same healing rule as the other profiles).
- Scheduling: it is the fourth stage of the existing background profile job («Completar / reintentar perfiles»), after spectral, danceability and edges. That job runs on its own thread off the UI, analyses **one track at a time** for this stage (essentia decodes the whole file), commits each result as it finishes, and can be cancelled. Cost measured in the research: about 1.06 s per track (0.95 s decoding + 0.12 s for the key), about 3.1 h for 10 390 tracks on one core. The profile summary shows «Tonalidad (segundo detector): N pendientes.» while tracks are pending, and progress names the stage «tonalidad (segundo detector)». A track counts as profile-complete only once its key estimate exists, as long as essentia is available (next point).
- Availability is per stage. The spectral, danceability and edge stages need librosa; only the key stage needs essentia (`key_dependencies_available` in `headless/profiles.py`). If essentia cannot be imported, only the key stage is skipped: the other three run as before, nothing is counted as failed, and `profiles.status` sends the additive field `keyAvailable: false` (`true` otherwise; absent from cores without a key stage). `keyPendingCount` still counts the tracks without an estimate, and the summary reads «Tonalidad (segundo detector): no disponible (falta essentia); no bloquea los perfiles.» instead of the pending count. The whole job reports «Perfiles no disponibles» only when librosa is missing.
- Readiness rule: a track is profile-complete once every **available** stage is done. With essentia the key stage counts; without it, it does not, so «Perfiles completos» is reachable and the remaining-time estimate excludes the key stage. Once essentia imports again, the key stage counts again and its tracks show as pending.
- Migration v8 → schema v9 is additive (`ALTER TABLE tracks ADD COLUMN key_estimate_json TEXT`, only when missing) and idempotent. The usual pre-migration copy `tracks.db.schema-v8.bak` is written first and restored if the migration fails. Old rows read as not analysed. Legacy import accepts v5-v9 sources.

## Rule

A track's key is **«dudosa»** when its stored Mixed In Key key (case-insensitive) equals neither the `edma` nor the `bgate` estimate. A track that was not analysed, or has no stored key, is never doubtful. The single helper is `key_is_doubtful` in `audio/key_estimate.py`; `key_doubt_alternatives` returns the keys to show (`edma` first, `bgate` too when it differs).

Why this rule: on 400 sampled tracks, Mixed In Key matched `edma` exactly on 68.8 % and `bgate` on 70.0 %, and when `edma` and `bgate` agreed with each other, Mixed In Key matched them on only 76.4 % (246 of 322). Disagreeing with both detectors is the clearest available sign that the key needs a listen. It is a disagreement between programs, not proof of an error: nobody knows which one is right.

## UI

Wherever a library track's key is shown — the library and review tables, the saved-playlist editor and the opening-track picker — a doubtful key carries plain Spanish text next to it: «Tonalidad dudosa: otro detector dice 9A» when both detectors agree, or «Tonalidad dudosa: otros detectores dicen 9A y 10B» when they differ (`keyDoubtText`/`keyText` in `desktop-electron/renderer/model.ts`). The backend sends `keyDoubtful` and `keyEstimate` (`{"edma": …, "bgate": …}` or `null`) on every public track. Live-follow deck entries come from Serato history, not library tracks, and show no warning.

## Recommendation

For a pair where either track's key is doubtful, the harmonic component is multiplied by `KEY_DOUBT_HARMONIC_FACTOR` = 0.75 (`recommendation/scoring.py`), once per pair, and the transition carries a warning per doubtful track, for example «Tonalidad dudosa en la pista izquierda: otro detector dice 3B; la compatibilidad armónica cuenta al 75%». The pair is never rejected and every other component is unchanged.

Why 0.75: Mixed In Key agreed with both detectors on about three tracks in four (76.4 %; its maker reports 77 % on GiantSteps+), so about one key in four is in question. The pair keeps three quarters of its harmonic credit instead of full credit, an exact-key pair (1.0 → 0.75) still outranks an incompatible one (0.0), and the DJ is told to listen.

Pairs with no doubtful key score exactly as before: `tests/test_key_doubt_scoring.py` compares 264 pair scores with `tests/fixtures/key_doubt_golden.json`, captured from base `a2d50db` with `tests/fixtures/key_doubt_library.py`, both without estimates and with estimates that agree with the stored key.
