# Library data report

A read-only report of library data worth fixing by hand (S13):

```bash
python -m xfinaudio.headless.library_report --data-dir "<XfinAudio data folder>" --output informe-biblioteca.csv
```

`--output` is optional: without it the CSV is printed on screen. The file must not exist yet, so the
command never replaces a file, and the library's own database files (`tracks.db` and its `-wal`, `-shm`,
`-journal` and `.bak` companions) are refused under any alias. The database is opened with SQLite
`mode=ro`; nothing else is written: no database change, no tag, no music file. The summary lines go to
standard error, for example:

```text
Artistas casi iguales: 384 pares
Género distinto a la carpeta: 2165 pistas
Archivos que no se pueden analizar: 21 pistas (perfiles que faltan; si «Completar perfiles» todavía no corrió, están pendientes)
```

The CSV has one `seccion` column and three sections:

| Section | Rule |
|---|---|
| `artistas casi iguales` | Two artist names written differently that the repeated-track rule of `quality/duplicate_tracks.py` treats as one artist: names are compared as that rule folds them (case, accents, punctuation and one leading article ignored, so «Toto» / «Toto.» and «Björk» / «Bjork» pair even under 6 characters), then with its edit allowance (0 under 6 characters, 1 from 6, 2 from 12). `tipo` is `error de escritura` (a typo, «Ray Partker Jr.» / «Ray Parker Jr.») or `mayúsculas, acentos o signos` when only that folding separates them («ABBA» / «Abba», «The Beatles» / «Beatles»). Names the normalizer shortens (a `feat.` credit) are credits, not spellings, and are left out; codes that differ only in digits (`DJE200101` / `DJE200105`) are not typos. Each row gives both track counts (`pistas`, `otras_pistas`) and one example path per name. |
| `género distinto a la carpeta` | Only under a library root named `por_genero`: the first folder below it is the genre (`…/por_genero/<Genre>/…`). A track is listed when its genre tag names neither that folder nor one part of it; tags and folders are split on `,` and `&`, so `Disco, Funk & Soul` agrees with `Disco` and `Pop` with `Pop & Dance`. Tracks without a genre tag are not listed. Without such a root the summary says `no aplica`. |
| `archivos que no se pueden analizar` | Tracks with a spectral, danceability or edge profile still missing (the edge profile only for tracks of 65 s or more), with the missing analyses in `analisis_que_faltan`. After «Completar perfiles» has run these are the files the analysis could not decode. |

## «no se pueden analizar» in the app

The profile status (`profiles.status`) sends an additive `unanalyzableCount`. A track counts there, and no
longer in `pendingCount`, once the same analysis stage found no profile for the same file (same size and
modification time) in 2 completion runs. One failed run can be a passing problem, so
it stays pending; an unreachable file (an unplugged volume) never counts; a changed file starts again.
The per-analysis pending counts still include these tracks, and «Completar / reintentar perfiles» still
retries them. The status line shows `Perfiles: N pendientes · M fallidos · K no se pueden analizar`.
A run that finds the profile clears that analysis's count.

The count is stored in the app's own `tracks.db`, in the table `profile_decode_failures` (one row per
file path and analysis stage, with the file identity and the number of failed runs), so it survives a
restart: right after the app starts, before any run, these tracks already show as «no se pueden
analizar». Music files and Serato data are never touched. The table is added on open with
`CREATE TABLE IF NOT EXISTS`, so the change is additive, idempotent and needs no schema version bump; an
older app version ignores the table. (Before this, the count lived in memory and a restart showed the
tracks as pending until 2 more runs had failed.)
