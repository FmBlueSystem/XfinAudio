# Variable-tempo BPM and the BPM review list

## Detection (scan, schema v8)

- Source: Serato's own beatgrid, the Vorbis comment `SERATO_BEATGRID` (base64), decoded read-only by `src/xfinaudio/metadata/serato_beatgrid.py`.
- Rule: a track is **tempo variable** when the grid has **more than one marker**. Serato writes one marker for a fixed grid and adds one per tempo change, and only the terminal marker carries a BPM.
- Stored per track: `tempo_variable` (0/1), `tempo_marker_count` (Serato marker count, `NULL` without a grid) and `serato_bpm` (the terminal marker BPM, `NULL` without a grid). The blob itself is not persisted.
- Limit: Mixed In Key's `BEATGRID` JSON carries one `tempo` plus the beat list; it gives no marker count, so it does not decide the flag. Tempo changes are not inferred from its beats.
- Limit: MP3/AIFF keep the grid in a binary ID3 `GEOB` frame that the scanner summarizes without its bytes, so those files read as "no grid" and never show «BPM variable».
- Rescan needed: an existing database migrated to v8 has no grid facts. Every track reads as fixed tempo, and the review list is empty, until the library is rescanned once.
- Migration v7 → v8 is additive (`ALTER TABLE … ADD COLUMN`, only for missing columns) and idempotent. The usual pre-migration copy `tracks.db.schema-v7.bak` is written first. Old rows read as fixed tempo with no grid until the next scan re-reads their tags.

## Recommendation

- When either track of a pair is tempo variable, `VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT` (2 points) is subtracted from the BPM difference (`variable_tempo_bpm_allowance` / `bpm_gate_difference_percent` in `recommendation/scoring.py`). The pair is kept, and it carries the explanation and warning «Tempo variable…».
- The same helper feeds the BPM score and every 3 % generation gate: neighbour checks, manual-prefix check, slot DP, reachability and the post-sequencing drop in `recommendation/playlist_service.py`, and the playable-edge test, neighbour lookup and unplayable penalty in `recommendation/optimizer.py`. A variable pair may therefore sit up to 5 % apart; 6 % is still rejected.
- Fixed-tempo pairs use an allowance of 0 and behave exactly as before: `tests/test_tempo_variable_bpm.py` pins scores, and `tests/test_tempo_variable_gate.py` pins generated lists and neighbour sets captured from base `44c5c41` (`tests/fixtures/fixed_tempo_golden.json`).
- The DJ readiness «Continuidad de BPM» check still reports the raw jump, so a 4 % variable pair shows as «needs review» (export allowed).

## UI

«BPM variable» is shown next to the BPM in the library table, the list editor and the opening-track picker (`desktop-electron/renderer/model.ts` `bpmText`, `track-search.ts` `trackChoiceBpm`). The backend sends it as `bpmVariable` on every public track.

## Review list (read-only)

```bash
python -m xfinaudio.headless.bpm_review --data-dir "<XfinAudio data folder>" --output revisar-bpm.csv
```

- `--output` is optional: leave it out to print the list to standard output.
- The `--output` file must not exist yet. It is created exclusively, so an existing file is never replaced, and `tracks.db` and its `-wal`, `-shm`, `-journal` and `.bak` files are refused under any alias (symlink or relative path). Either case exits with code 2 and a Spanish message («No se guardó la lista: …»).

- Lists tracks where Mixed In Key's BPM (`tracks.bpm`) and Serato's grid BPM (`tracks.serato_bpm`) are more than 2 % apart and `high / low` is 2 within 2 % (`doble/mitad`) or 1.5 within 2 % (`2/3 o 3/2`).
- CSV columns: `tipo`, `bpm_mixed_in_key`, `bpm_serato`, `proporcion`, `marcadores_serato`, `artista`, `titulo`, `ruta`. Text cells are spreadsheet-escaped.
- The database is opened with SQLite `mode=ro`; nothing is migrated or backed up, and no tag is written into music files. The only write is the `--output` file; without it the list goes to standard output.
- Exit code 2 with a Spanish message when there is no `tracks.db` or it has no Serato BPM yet (open the app and rescan first).
