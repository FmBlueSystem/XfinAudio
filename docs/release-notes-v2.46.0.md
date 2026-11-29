# XfinAudio 2.46.0 Release Notes

Date: 2026-11-29

## Summary

2.46.0 is an **unreleased beta/source candidate** built on 2.45.0. It follows
more findings from testing a full set-preparation cycle, this time about the
library's own data:

- **A new «Duración de las pistas» check** warns about short edits inside a set
  of long tracks. It is a review notice and never blocks the export.
- **A read-only `library_report` command** lists library data worth fixing by
  hand: near-identical artist names, genre tags that disagree with their
  `por_genero` folder, and files the profiles cannot analyse.
- **Tracks the analysis keeps failing on show as «no se pueden analizar»**
  instead of staying pending forever.
- **The profile status contract changes:** `pendingCount` no longer includes
  those tracks, and a new additive `unanalyzableCount` carries them.

No schema change: **no rescan and no profile run are needed** after updating.

## «Duración de las pistas»

Before this version, a 2:45 radio edit inside a list of 6- and 7-minute
extended mixes went unnoticed until the DJ reached it.

What changed:

- The review readiness has a new check, **«Duración de las pistas»**. When the
  list's median track length is over 5:00, every track under 3:00 is named once
  with its length, for example «Hay 1 versión corta (menos de 3:00) en un set de
  pistas largas: Billie Jean 2:45 — exportación permitida; cámbiala por la
  versión extendida si quieres duraciones parecidas».
- A track repeated in the list counts once, both for the median and for the
  names. Tracks without a known length are left out. At most five tracks are
  named; the rest are counted as «N más».
- The check is **needs_review and never blocks** the export. With no short
  edits, or a median of 5:00 or less, it reads «Duraciones parecidas: no hay
  versiones cortas en un set de pistas largas».

## `library_report`: library data to fix by hand

```bash
python -m xfinaudio.headless.library_report --data-dir "<XfinAudio data folder>" --output informe-biblioteca.csv
```

The CSV has one `seccion` column and three sections:

- **`artistas casi iguales`**: two artist names written differently that the
  repeated-track rule treats as one artist. `tipo` says whether it is a typo
  (`error de escritura`, «Ray Partker Jr.» / «Ray Parker Jr.») or only case,
  accents or punctuation (`mayúsculas, acentos o signos`, «ABBA» / «Abba»).
  Each row gives both track counts and one example path per name.
- **`género distinto a la carpeta`**: only under a library root named
  `por_genero`, whose first folder is the genre. A track is listed when its
  genre tag names neither that folder nor one part of it (`Disco, Funk & Soul`
  agrees with `Disco`). Tracks without a genre tag are not listed; without such
  a root the summary says `no aplica`.
- **`archivos que no se pueden analizar`**: tracks with a spectral,
  danceability or edge profile still missing, with the missing analyses in
  `analisis_que_faltan`. After «Completar perfiles» has run, these are the files
  the analysis could not decode; before it, they are simply pending.

Output safety:

- The database is opened with SQLite `mode=ro`. **Nothing else is written**: no
  database change, no tag, no music file.
- `--output` must not exist yet, so the command never replaces a file, and the
  library's own database files (`tracks.db` and its `-wal`, `-shm`, `-journal`
  and `.bak` companions) are refused as output under any alias. The CSV is
  created exclusively.
- Without `--output` the CSV is printed on screen; the summary lines always go
  to standard error.

Details: [docs/library-report.md](library-report.md).

## «no se pueden analizar»

Before this version, a file the analysis could not decode stayed «pendiente» on
every run, so profile completion never looked finished.

What changed:

- A track counts as **«no se pueden analizar»** once the same analysis stage
  found no profile for the same file (same size and modification time) in **2
  completion runs**. One failed run can be a passing problem, so the track stays
  pending after it; an unreachable file (an unplugged volume) never counts, and
  a changed file starts again.
- The status line shows, for example, «Perfiles: 12 pendientes · 0 fallidos · 3
  no se pueden analizar».
- These tracks are still retried by «Completar / reintentar perfiles», and a
  track that later succeeds leaves the count.
- **The marker is kept in memory**: after the app restarts, these tracks show
  as pending again until 2 more runs fail on them.

## `pendingCount` and `unanalyzableCount`

- `profiles.status` sends a new additive **`unanalyzableCount`**.
- **`pendingCount` now excludes unanalysable tracks**:
  `readyCount + pendingCount + unanalyzableCount = totalTracks`.
- The per-analysis pending counts (`spectralPendingCount`,
  `danceabilityPendingCount`, `edgePendingCount`) still include these tracks.
- A status without `unanalyzableCount` is still accepted by the desktop app and
  read as before.

## How it was verified

- Python: **full suite 4097 passed**; `ruff check`, `ruff format --check` and
  `pyright` clean.
- Desktop: `npm test` in `desktop-electron` passes (1174 tests, 1160 passed,
  14 skipped locally).
- Focused tests: `tests/test_track_length_check.py`,
  `tests/test_library_report_cli.py`, `tests/test_headless_profiles_status.py`,
  `tests/test_probe_cycle_data.py` and the Electron tests `profiles.test.mjs`,
  `profiles-compat.test.mjs` and `renderer.profiles-app.test.mjs`.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.46.0**.

## Known limitations

- The length check reads the library's stored durations; it does not analyse
  the audio.
- The «no se pueden analizar» count is not saved between app sessions.
- `library_report` only reports; every fix is made by hand in the DJ's own
  tools.
- The 2.46.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
