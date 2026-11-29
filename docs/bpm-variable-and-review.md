# Variable-tempo BPM and the BPM review list

## Detection (scan, schema v8)

- Source: Serato's own beatgrid, the Vorbis comment `SERATO_BEATGRID` (base64), decoded read-only by `src/xfinaudio/metadata/serato_beatgrid.py`.
- Rule: a track is **tempo variable** when the grid has **more than one marker** **and** its segment tempos spread **more than 2 %** (`VARIABLE_TEMPO_SPREAD_PERCENT`). Each non-terminal marker holds a position (float32 s) and a beat count to the next marker, so its segment plays at `60 · beats / (next position − position)` BPM; the terminal marker's BPM is the last segment's. Spread = `(max − min) / median` of the segment BPMs, in percent. Exactly 2 % is not variable. A grid whose segments are corrupt or degenerate (non-increasing positions, zero beats, NaN/inf, non-positive BPM) keeps its marker count but is not flagged.
- Why the spread: Serato adds a marker even for a small drift. With the first rule (more than one marker), 8 182 of the 10 370 gridded tracks (79 %) were flagged, and most of them agree with Mixed In Key within 0.5 %.

### Threshold measurement (real library, 2026-11)

Read-only decode of `SERATO_BEATGRID` in all 10 390 FLAC files under the library root: 10 370 have a grid (2 188 single-marker, 8 182 multi-marker, 0 with degenerate segments). Spread of the multi-marker grids: p50 1.82 %, p75 4.33 %, p90 6.72 %, p95 10.41 %, p99 26.5 %.

Classes compare the Mixed In Key `BPM` tag with Serato's terminal BPM on the raw pair (`|hi − lo| / lo`), as in the BPM research: 7 750 agree within 0.5 %, 958 differ by more than 2 %.

| Spread threshold | Flagged (of 10 370) | Flagged among MIK/Serato within 0.5 % (7 750) | Flagged among MIK/Serato > 2 % apart (958) |
|---|---|---|---|
| marker count only (old rule) | 8 182 (78.9 %) | 71.9 % | 99.0 % |
| 0.5 % | 6 543 (63.1 %) | 51.0 % | 97.8 % |
| 1 % | 5 708 (55.0 %) | 42.8 % | 96.7 % |
| **2 % (chosen)** | **3 828 (36.9 %)** | **24.3 %** | **95.3 %** |
| 3 % | 2 903 (28.0 %) | 16.7 % | 88.6 % |
| 5 % | 1 592 (15.4 %) | 8.0 % | 64.5 % |

2 % is the knee: it removes about two thirds of the flags on tracks where both programs agree (71.9 % → 24.3 %) while still flagging 95.3 % of the real disagreements. 3 % loses 7 more points of disagreement coverage, and 5 % misses a third of them.
- Stored per track: `tempo_variable` (0/1), `tempo_marker_count` (Serato marker count, `NULL` without a grid) and `serato_bpm` (the terminal marker BPM, `NULL` without a grid). The blob itself is not persisted.
- Limit: Mixed In Key's `BEATGRID` JSON carries one `tempo` plus the beat list; it gives no marker count, so it does not decide the flag. Tempo changes are not inferred from its beats.
- Limit: MP3/AIFF keep the grid in a binary ID3 `GEOB` frame that the scanner summarizes without its bytes, so those files read as "no grid" and never show «BPM variable».
- Rescan needed for the spread rule too: no column was added (only `tempo_variable` changes meaning), so a database scanned with the marker-count rule keeps its old flags until the next rescan re-reads the tags.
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
