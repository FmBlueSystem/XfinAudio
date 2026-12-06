# XfinAudio 2.53.0 — Metadata-Driven DJ Playlist Intelligence

_by **BlueSystemAudio**_

XfinAudio is a GPL-3.0-only desktop DJ playlist assistant for DJs who already organize tracks in tools like Mixed In Key and Serato DJ Pro, but need a faster, safer, explainable way to turn a large metadata-rich library into playable playlist candidates.

It does not mix audio or detect BPM, it always keeps the Mixed In Key key (its only key analysis is an advisory key cross-check that warns when a key looks doubtful), and it does not replace DJ judgment. It is a local desktop decision-support tool: it reads metadata, persists a searchable library, recommends musically coherent track sequences, explains every transition, and exports safe Serato crate worklists that help the DJ prepare, validate, and improve the library.

**2.53.0 is an unreleased beta/source candidate.** It adds AI-guided playlist improvement, removes the legacy Qt package, auto-detects the Serato destination folder during crate export, hardens the desktop shell (core supervision, support logs, a backup before schema migrations), finds the Serato folder on its own, picks the opening track with a search box, chooses the preferred genre from a compatible-first list, shows when each operation is running, done, cancelled or failed, exports a set as a Serato crate tree — «Dividir en tramos» on the export options screen writes one parent crate with every track plus one child crate per N tracks, in a single all-or-nothing confirmation, while a one-click quick export still writes the single crate — keeps every crate it writes under the one **XfinAudio** parent crate in Serato, so a saved playlist or a name typed on the options screen becomes **XfinAudio › 22 nov** while a crate the DJ already keeps at the Serato root is never moved, renamed or replaced, opens **Opciones de exportación** directly from the review screen and from each saved playlist card instead of only from the notice a quick export leaves, and verifies the source tracks once per confirmed export instead of before every crate, so a five-crate tree no longer reloads the source 29 times and a single crate no longer reloads it 9 times, offers one action in the profiles area while the library reports «Cambios detectados», «Reescanear y completar perfiles», so a stale library no longer leaves profile completion blocked with no way forward, and states how many tracks are pending per analysis (espectral, bailabilidad, bordes) next to a measured remaining time such as «Faltan unas 3 h 20 min», and offers a third split choice in «Dividir en tramos», «Por fases de energía», which plans a crate tree by the set's own energy phases — the tracks' Mixed In Key energies, smoothed and split into Apertura, Subida, Pico and Cierre with at least two tracks each, children named `<n> <Fase> (<first>-<last>)` under the same XfinAudio parent naming — disables «Pistas por tramo» in that mode, lists the phase crates in the preview and the system confirmation, and says in Spanish why a set cannot be split, exporting it as the parent alone. Start with the [new desktop source guide](desktop-electron/README.md), [exact migration scope](desktop-electron/MIGRATION_SCOPE.md), and [2.53.0 changes / Cambios](docs/release-notes-v2.53.0.md), [2.7.0 record](docs/release-notes-v2.7.0.md), [2.6.0 record](docs/release-notes-v2.6.0.md), [2.5.0 record](docs/release-notes-v2.5.0.md) ([2.3.1 record](docs/release-notes-v2.3.1.md)). The Qt application has been removed in this cycle; its historical workflows below remain for reference only. New-app loudness writes require a scope preview and native confirmation; they are not the legacy automatic-write policy described below. AI remains off by default.

**2.53.0 es un candidato beta de código fuente, sin release.** Añade la mejora guiada de playlists con IA, elimina el paquete Qt legacy, detecta automáticamente la carpeta destino de Serato al exportar crates refuerza la app de escritorio (supervisión del core, registros de soporte, copia de seguridad antes de migrar el esquema), encuentra sola la carpeta de Serato, elige la pista de apertura con un buscador, elige el género preferido de una lista con los compatibles primero, muestra si cada operación está en curso, terminó, se canceló o falló, exporta un set como árbol de crates de Serato: «Dividir en tramos» en la pantalla de opciones escribe un crate padre con todas las pistas y un crate hijo por cada N pistas, con una sola confirmación de todo o nada, mientras que la exportación rápida de un clic sigue escribiendo un solo crate, deja todos los crates que escribe dentro del crate padre **XfinAudio**, de modo que una playlist guardada o un nombre escrito en la pantalla de opciones pasa a ser **XfinAudio › 22 nov** mientras que un crate que el DJ ya tiene en la raíz de Serato nunca se mueve, renombra ni reemplaza, abre **Opciones de exportación** directamente desde la pantalla de revisión y desde cada tarjeta de playlist guardada en vez de solo desde el aviso que deja una exportación rápida, y comprueba las pistas de origen una sola vez por exportación confirmada en vez de antes de cada crate, de modo que un árbol de cinco crates ya no recarga el origen 29 veces y un solo crate ya no lo recarga 9 veces, ofrece una única acción en el área de perfiles mientras la biblioteca muestra «Cambios detectados», «Reescanear y completar perfiles», de modo que una biblioteca desactualizada ya no deja el análisis de perfiles bloqueado sin salida, e indica cuántas pistas quedan pendientes por análisis (espectral, bailabilidad, bordes) junto a un tiempo restante medido como «Faltan unas 3 h 20 min», y ofrece una tercera opción de división en «Dividir en tramos», «Por fases de energía», que planifica un árbol de crates por las fases de energía del propio set — las energías Mixed In Key de sus pistas, suavizadas y divididas en Apertura, Subida, Pico y Cierre con al menos dos pistas cada una, con hijos llamados `<n> <Fase> (<primera>-<última>)` bajo el mismo nombrado del padre XfinAudio — desactiva «Pistas por tramo» en ese modo, enumera los crates de fase en la vista previa y en la confirmación del sistema, y explica en español por qué un set no se puede dividir, exportándolo como el crate padre solo. Consulta la [guía nueva](desktop-electron/README.md), el [alcance exacto](desktop-electron/MIGRATION_SCOPE.md), los [cambios de 2.53.0](docs/release-notes-v2.53.0.md), el [registro de 2.7.0](docs/release-notes-v2.7.0.md), el [registro de 2.6.0](docs/release-notes-v2.6.0.md), el [registro de 2.5.0](docs/release-notes-v2.5.0.md) y el [registro de 2.3.1](docs/release-notes-v2.3.1.md). No reemplaza automáticamente la app instalada ni importa datos reales. Los binarios V12 previos conservan su versión original.

Developed by **Freddy Molina** at **[BlueSystem.io](https://bluesystem.io)** — Audio Division.

---

## Table of contents

- [English](#english)
  - [The pain XfinAudio solves](#the-pain-xfinaudio-solves)
  - [What XfinAudio does](#what-xfinaudio-does)
  - [Optional AI and local control](#optional-ai-and-local-control)
  - [Core DJ workflow](#core-dj-workflow)
  - [Technical techniques used](#technical-techniques-used)
  - [Application features](#application-features)
  - [Recommendation strategies](#recommendation-strategies)
  - [DJ software export model](#dj-software-export-model)
  - [Safety posture and non-goals](#safety-posture-and-non-goals)
  - [Install](#install)
  - [Quick start for development](#quick-start-for-development)
  - [Release gates](#release-gates)
  - [License and dependency caveats](#license-and-dependency-caveats)
- [Español](#español)
  - [El dolor que XfinAudio viene a resolver](#el-dolor-que-xfinaudio-viene-a-resolver)
  - [Qué hace XfinAudio](#qué-hace-xfinaudio)
  - [IA opcional y control local](#ia-opcional-y-control-local)
  - [Flujo DJ principal](#flujo-dj-principal)
  - [Técnicas usadas](#técnicas-usadas)
  - [Características de la app](#características-de-la-app)
  - [Estrategias de recomendación](#estrategias-de-recomendación)
  - [Modelo de exportación a software DJ](#modelo-de-exportación-a-software-dj)
  - [Postura de seguridad y no-objetivos](#postura-de-seguridad-y-no-objetivos)
  - [Instalación](#instalación)
  - [Inicio rápido para desarrollo](#inicio-rápido-para-desarrollo)
  - [Compuertas de release](#compuertas-de-release)
  - [Licencia y dependencias](#licencia-y-dependencias)

---

# English

## The pain XfinAudio solves

A DJ library can easily contain thousands of tracks with partially useful metadata: BPM, Camelot key, energy, genre, subgenre, mood, tags, edits, versions, and source-specific fields. The real problem is not just owning music; the real problem is turning that library into a sequence that makes sense in a booth.

Common DJ workflow pain points:

| Pain | What goes wrong without tooling | How XfinAudio helps |
|---|---|---|
| Huge libraries are hard to navigate | The DJ scrolls by memory, loses time, and repeats familiar tracks. | XfinAudio persists the scanned library, adds search, status filters, sortable columns, and focused candidate pools. |
| Harmonic compatibility is easy to forget under pressure | A track can look right by genre but clash by key. | The app scores Camelot-compatible transitions and surfaces key warnings. |
| BPM jumps can be musically impossible | A generated sequence may jump from 102 BPM to 122 BPM and break the mix. | Generated adjacent transitions are guarded by a maximum 3% BPM-difference rule. |
| Genre and vibe mismatches hide behind good BPM/key scores | A technically compatible transition can still feel wrong. | Genre, subgenre, mood, and tag overlap are part of the score and warning model. |
| Metadata cleanup is tedious | The DJ may not know which tracks are missing BPM, key, or energy. | XfinAudio separates complete/incomplete tracks and exports Missing BPM, Missing Key, and Missing Energy Serato worklists. |
| Serato export is easy to get wrong | Writing the wrong crate path or replacing the same crate repeatedly creates confusion. | The app writes non-overwriting, strategy-grouped crates under Serato `Subcrates` using the expected crate naming convention. |
| Black-box recommendations are hard to trust | A DJ should not accept a generated playlist blindly. | Every transition is reviewed with component scores, explanations, and warnings before export. |

The point is simple: XfinAudio reduces preparation friction without taking away musical control. The DJ still leads. The app makes the library easier to inspect, sequence, explain, and improve.

## What XfinAudio does

XfinAudio scans existing audio metadata, stores normalized track records, builds deterministic playlist recommendations, explains the quality of the transitions, and exports playlist artifacts.

It is designed around this principle:

> Metadata first, DJ control always. Review the loudness write-back warning before scanning.

Current scope:

- Local desktop app: Qt/PySide6 is no longer a dependency of XfinAudio; the Electron application is the only desktop runtime.
- Python 3.12 package distributed from source/wheel.
- Read-only metadata scanning through mutagen.
- Mixed In Key-oriented metadata parsing.
- SQLite persistence for scanned library records.
- Strategy-based playlist recommendation.
- DJ Prep Copilot planning with Safe, Balanced, and Adventurous variants from one set intent.
- Explainable transition scoring.
- Serato crate export and metadata-cleanup worklists.
- **English/Spanish localization** with language selection and restart; some surrounding controls remain in English.
- **Duration column** read from audio file metadata.
- **Spectral color badges** (RED/GREEN/BLUE/MIXED) computed from audio frequency bands and shown in the library table.
- **Lazy spectral completion** — metadata scan returns tracks immediately; colors are filled in the background.
- **Spectral Cohesion control** — a Build Playlist slider that makes adjacent tracks prefer similar spectral colors.
- **Same Color strategy** — maximizes spectral similarity for a cohesive timbre.
- **Custom app icon** for macOS dock and PyInstaller bundles.
- **Integrated audio preview** — listen to tracks directly from the library table without leaving the app.
- **Playlist persistence** — save, edit, rename, and re-export playlists via the "My Playlists" screen.
- **Multi-software export** — export playlists to Rekordbox XML, Traktor NML, and VirtualDJ list XML in addition to Serato crates.
- **Live Assistant mode** — manual session guidance with locally scored candidates, readiness and set history.
- Manual desktop QA required before any release claim.

For harmonic scoring concepts, Camelot movement, strategy intent, and current non-goals, see [docs/harmonic-mixing.md](docs/harmonic-mixing.md).

## Optional AI and local control

The NaN (Nan Builders) integration makes real provider requests when configured,
enabled and explicitly requested. Automated tests inject synthetic replies;
they do not prove real-provider availability or response quality. The local
engine owns track selection/order, scoring, readiness and export in both cases.

| Workflow | Optional AI | Local authority and review step |
|---|---|---|
| Library | Interpret a request as genre/BPM/key/energy filters | Edit visible fields, then apply; missing metadata stays unknown |
| Create | Interpret duration, style and constraints | Confirm the editable intent, generate local variants, then choose one |
| Review | Narrate already computed transitions and risks | Inspect engine facts and replacement previews; commentary cannot edit the set |
| My Playlists | Find/compare candidates using anonymous IDs and aggregates | Search, descriptions and comparisons stay local; deletion asks for confirmation |
| Editor | Interpret shortening or energy requests | Preview, apply to draft and save are separate; locks, exclusions and dirty drafts are protected |
| Metadata | Explain missing-field counts and priorities | Priorities come from actual gaps; AI never fills or writes tags |
| Live | Explain locally ranked candidates | Current track is manual; AI cannot rerank, control playback or detect what is playing |
| Settings | Explicit configuration and connection test | No key field; opening Settings sends nothing |

AI is **off by default**. Follow [secure AI setup](docs/ai-settings.md), review the
recipient and data disclosure, then opt in to the specific action. No audio is
uploaded. Library/Editor requests, anonymous playlist aggregates and computed
Metadata/Live facts have different scopes; Create and Review disclose their own
metadata context. Never put private information or credentials in free text.

Offline Library filters, local planning/review, playlist editing, metadata help,
manual Live guidance and **direct deterministic Serato export** remain available
without an AI subscription, key or network. Provider errors expose Configure AI,
Cancel and explicit retry; cancellation cannot recall a request already sent.
Export still requires preview and explicit confirmation, with backups/validation;
AI never writes crates or the live Serato database V2.

See [workflow boundaries and examples](docs/ai-workflows.md) for the data scopes,
confirmation steps and limits of generated commentary.

## Core DJ workflow

### 1. Prepare metadata outside XfinAudio

XfinAudio expects the DJ to prepare metadata using existing DJ/library tools, especially Mixed In Key and Serato.

Important metadata fields:

- Title
- Artist
- BPM
- Camelot key
- Energy level
- Genre
- Tags / subgenre / mood / DJ zone-style metadata
- **Duration** (read automatically from file headers)

XfinAudio does not detect BPM from waveforms, and the key it uses is always the Mixed In Key key. It reads the metadata that is already present; the only audio analysis of key is the advisory key cross-check described in [`docs/key-doubt-warning.md`](docs/key-doubt-warning.md).

### 2. Scan the music folder

The desktop app scans supported audio files recursively:

- `.aif`
- `.aiff`
- `.flac`
- `.m4a`
- `.mp3`
- `.wav`

Metadata scanning itself is read-only. The automatic loudness stage is the exception:
The loudness setting is enabled by default and gates both analysis and automatic tag writing; it writes loudness only into its own tag and never changes comment or description fields. There is no separate tag-write switch.

Loudness is stored only in its own tag: `XFINAUDIO_LOUDNESS` (FLAC Vorbis comment),
`TXXX:XFINAUDIO_LOUDNESS` (ID3 in MP3/WAV/AIFF) and the freeform atom
`----:com.bluesystemio.xfinaudio:XFINAUDIO_LOUDNESS` (M4A). Comment and description
fields — FLAC COMMENT/DESCRIPTION, ID3 COMM frames, MP4 ©cmt/desc — are never written
or changed. Files processed by earlier versions, which put a loudness line in the
comment, keep that line: it is neither removed nor restored, and their loudness still
reads back from the structured tag those versions also wrote. To stop all tag writing,
disable **Enable loudness analysis** in Settings.
Audio samples are not rewritten by this tag writer.

**Loudness completeness:** for otherwise measurable inputs shorter than 60 seconds,
the `too_short` partial status retains valid integrated LUFS and true peak but
omits LRA. Such results cannot write the complete three-metric automatic loudness
tags. Inputs of at least 60 seconds remain eligible when all other validity
checks pass. Below-gate input without measurable integrated loudness is rejected;
a reported floor value is not accepted as a real LUFS measurement. Results stored with older analysis
cache/tag schemas are no longer trusted as complete; re-analysis is needed.

This is XfinAudio's conservative **LRA completeness policy**. [EBU Tech 3341,
§2.4, p.6](https://tech.ebu.ch/docs/tech/tech3341.pdf#page=6) requires an indication
that LRA is not yet stable during the first 60 seconds; XfinAudio chooses to omit
that LRA from a complete profile. It does not mean LUFS requires 60 seconds or
that all short clips are unmeasurable. Synthetic checks exercise the production
FFmpeg path; they are not official meter certification or native macOS/audio-listening QA.

During scan, the app:

- Reads tags using mutagen.
- Normalizes Mixed In Key metadata.
- Marks each track as `complete` or `incomplete`.
- Records which required fields are missing.
- Persists the result in the app-owned SQLite database.
- Emits progress updates to keep the desktop UI responsive.
- Supports cooperative scan cancellation.

### 3. Browse and filter the library

The app loads the saved library on launch. If a previous scan folder exists, it restores it so the next scan can behave like a refresh.

Library browsing includes:

- Song search.
- Column sorting (double-click header).
- Column reordering (drag header).
- Complete/incomplete status filter.
- Missing-field filter for BPM, Key, and Energy.
- Visible Missing column.
- Genre and Tags/Subgenre columns.
- **Duration column** (formatted as `M:SS`).
- Path-safe row selection after sorting/filtering.

### 4. Select one or more anchor tracks

Playlist generation is intentionally anchored by DJ intent.

- One selected complete track becomes the playlist start.
- Multiple selected complete tracks become the opening manual order.
- Incomplete tracks are excluded from recommendations.
- The selected tracks are preserved while the app builds around them.

This is important: XfinAudio should not invent a set without respecting the DJ's starting point.

### 5. Choose a strategy

The DJ selects a strategy such as `harmonic_journey`, `warmup`, `build`, `peak_time`, `chill`, `same_energy`, `same_vibe`, or `same_color`.

Each strategy changes the scoring weights, filters, or sorting intent.

### 6. Review before export

After recommendation, the app shows:

- Ordered tracks.
- Strategy used.
- Transition score per track-to-track move.
- Key score.
- BPM score.
- Energy score.
- Tag score.
- Final score.
- Warnings.
- Quality summary.

The DJ should inspect this before exporting. This is not a blind automation tool.

### 7. Preview tracks before exporting (optional)

Use the integrated audio player to listen to tracks directly from the library table. Click the play button on any row to preview. The player coordinates so only one track plays at a time, and volume is persisted across sessions.

### 8. Save the playlist (optional)

If the playlist should be kept for later, use the **My Playlists** screen to save it with a custom name. Saved playlists can be reopened, edited via drag-and-drop, renamed, or deleted. They can also be re-exported to any supported DJ software without regenerating.

### 9. Export to DJ software

XfinAudio exports to **Serato**, **Rekordbox**, **Traktor**, and **VirtualDJ**.

Choose the target software from the export screen. Each exporter produces the native format expected by the target platform:

- **Serato**: crate files under `_Serato_/Subcrates` with `%%` hierarchy.
- **Rekordbox**: `DJ_PLAYLISTS` 1.0.0 XML.
- **Traktor**: NML v19 with collection and playlist nodes.
- **VirtualDJ**: `VirtualFolder` XML with artist-title entries.

All exports are strategy-grouped, timestamped, and non-overwriting.

Example logical Serato grouping:

```text
XfinAudio
└── Build
    └── 20260606-030500 - build - Stayin Alive - 2 tracks
```

Actual crate filename under `Subcrates`:

```text
XfinAudio%%Build%%20260606-030500 - build - Stayin Alive - 2 tracks.crate
```

### 10. Improve metadata and refresh

XfinAudio also exports metadata worklists:

```text
XfinAudio%%Metadata%%Incomplete%%...
XfinAudio%%Metadata%%Missing BPM%%...
XfinAudio%%Metadata%%Missing Key%%...
XfinAudio%%Metadata%%Missing Energy%%...
```

The intended loop:

1. Filter by `Incomplete` or a specific missing field.
2. Export the metadata worklist crate to Serato.
3. Complete the missing metadata in Serato or another metadata tool.
4. Return to XfinAudio.
5. Click `Scan Metadata` on the same folder.
6. Confirm the refresh delta: incomplete before → incomplete after; fixed count.

## Technical techniques used

### Metadata-first architecture

XfinAudio is deliberately metadata-first. It avoids expensive or legally sensitive audio DSP scope and focuses on fields DJs already manage. The single exception is the advisory key cross-check (essentia), which never replaces, overrides, or writes the Mixed In Key key; it only warns and lowers harmonic confidence (see [`docs/key-doubt-warning.md`](docs/key-doubt-warning.md)).

It reads:

- BPM from common BPM tags.
- Camelot key from Mixed In Key-style fields, standard key fields, or title fallback.
- Energy from Mixed In Key-style energy fields, grouping, publisher/comment patterns, or title fallback.
- Genre from standard genre tags.
- Tags from genre, mood, subgenre, DJ zone, and genre category-style fields.
- **Duration from audio file headers** (mutagen `info.length`), formatted as `M:SS`.

### Mixed In Key parsing contract

The parser normalizes raw tag dictionaries into a stable model:

```text
TrackRecord
├── title
├── artist
├── bpm
├── camelot_key
├── energy_level
├── duration
├── genre
├── tags
├── metadata_status
├── missing_required_fields
├── source_fields
└── raw_metadata
```

A track is complete only when BPM, Camelot key, and energy are present. Duration is displayed but not required for completeness.

### Deterministic transition scoring

Each transition is scored through transparent components:

| Component | What it measures |
|---|---|
| Harmonic score | Camelot compatibility between left and right track. |
| BPM score | Percent BPM distance using a fuzzy scoring curve. |
| Energy score | Distance between Mixed In Key-style energy levels. |
| Tag score | Overlap between genre, subgenre, mood, and tag metadata. |

The final score is a weighted average of available components. Missing required metadata produces warnings instead of pretending the transition is reliable.

### Camelot harmonic logic

The harmonic layer parses keys such as `11B`, validates the Camelot range, and scores musically meaningful moves. It also supports key-shift normalization during scoring, allowing a transition to be evaluated as if one side had been pitch shifted by semitones.

This matters for DJs because pitch/key adjustment can make a transition viable even when raw stored keys look less compatible.

### BPM guardrail: maximum 3% generated adjacent jump

Generated adjacent tracks are filtered so a generated transition does not exceed a 3% BPM difference.

This guardrail exists because BPM scoring alone is not enough. A sequence can have a decent overall plan but still contain a locally impossible jump. XfinAudio drops generated tracks that would break that rule and reports a warning.

Manual DJ-selected anchor/order tracks are still respected as controls; the guardrail protects generated continuation quality.

### Variable-tempo tracks («BPM variable»)

The scan reads Serato's own beatgrid (`SERATO_BEATGRID`, FLAC/Vorbis files) without writing anything. When the grid has more than one marker and its segments' tempos differ by more than 2 % (slowest to fastest, relative to the median), the tempo really changes inside the track (typical of live-played music), so its single BPM is not exact. Serato also adds markers for small drifts, which stay fixed tempo: on the author's library this flags 3 828 of 10 370 gridded tracks instead of 8 182 with the marker count alone. Such a track shows «BPM variable» next to its BPM in the library, the list editor and the opening-track picker.

A pair with a variable-tempo track is kept: its BPM difference is reduced by 2 points, both in the BPM score and in the 3% adjacency guardrail above (so it may sit up to 5% apart), and the transition carries the warning «Tempo variable…». Fixed-tempo pairs score and pass the guardrail exactly as before.

Limits: Mixed In Key's `BEATGRID` holds a single tempo and does not set the flag; MP3/AIFF files keep Serato's grid in a binary ID3 frame the scan does not keep, so they never show «BPM variable». An existing library shows no flags, or the earlier marker-count flags, until it is rescanned once with this version. See `docs/bpm-variable-and-review.md` for the threshold measurement.

To review tracks where Mixed In Key's BPM and Serato's grid BPM disagree as half/double (ratio 2 within 2%) or 2/3-3/2 (ratio 1.5 within 2%), run the read-only list:

```bash
python -m xfinaudio.headless.bpm_review --data-dir "<XfinAudio data folder>" --output revisar-bpm.csv
```

It shows both BPM values, the ratio, Serato's marker count and the file path. It opens the database read-only and writes no tag into music files; the only file it writes is the CSV named by `--output`. `--output` is optional (without it the list is printed on screen); the file must not exist yet, so the command never replaces a file, and the library's own database files are refused. See `docs/bpm-variable-and-review.md`.

To list library data worth fixing by hand (near-identical artist names, genre tags that disagree with their `por_genero/<Genre>` folder, and files the profile analysis cannot decode), run the read-only report:

```bash
python -m xfinaudio.headless.library_report --data-dir "<XfinAudio data folder>" --output informe-biblioteca.csv
```

It prints Spanish summary lines and writes one CSV; like the BPM list it opens the database read-only, `--output` is optional and the file must not exist yet. See `docs/library-report.md`.

### Doubtful keys («Tonalidad dudosa»)

The Mixed In Key key stays the authoritative key. As an advisory cross-check, the background profile job («Completar / reintentar perfiles») also estimates each track's key with essentia `KeyExtractor` (profiles `edma` and `bgate`), one track at a time, about 1 s per track, reading the audio only. A key is «dudosa» when the stored key equals neither estimate; unanalysed tracks are never doubtful. The library, the list editor and the opening-track picker then show a short mark next to the key, «8A ⚠ 9A?» (or «⚠ 9A/10B?» when the two estimates differ), on the same line so the row keeps its height; the full sentence «Tonalidad dudosa: otro detector dice 9A» is the hover tooltip and what a screen reader reads. In recommendations a pair with a doubtful key keeps 75% of its harmonic score, is never rejected and carries a warning. See `docs/key-doubt-warning.md`.

### Strategy profiles

Strategies are policy profiles, not random prompts. Each strategy defines:

- Name.
- Display name.
- Description.
- Harmonic/BPM/energy/tag weights.
- Optional energy range.
- Optional BPM range.
- Optional energy tolerance.
- Optional sort hint.
- Optional vibe metadata requirement.

This makes behavior testable and explainable.

### Candidate narrowing for desktop speed

The desktop app limits the interactive recommendation pool so a large library remains usable in a GUI workflow.

The pool keeps selected priority tracks, then favors compatible candidates based on shared vibe terms and closeness to anchors. This prevents the app from blocking while still keeping recommendations anchored in DJ intent.

The pool is sized by the slot: about 8 candidates per track the set will place, between 25 and 150. When the set traces an energy shape (Hora punta / «Máxima energía», Calentamiento, Harmonic Journey, Build), the pool takes candidates from each energy level in turn, so it keeps the levels the shape needs instead of only the opening's own level. Each prep variant (safe, balanced, adventurous) re-cuts its own pool with the same size and the same energy spread. A strategy that holds one level (Same Energy, Chill) keeps the narrower cut ranked by closeness to the opening. «Máxima energía» is a sustained high plateau: it stays high from the start and does not build up to a peak. The shape is measured over at least three energy levels: when the candidates only span E7–E8 (for example «Máxima energía» limited to the 1980s), one level is worth at most a third of the shape's weight, so the set keeps compatible keys instead of chaining key clashes just to stay one level higher, and may hold E7 at its ends.

*Cómo se reparte la energía:* la lista de candidatas se dimensiona según el set (unas 8 por pista, entre 25 y 150). Cuando la intención dibuja una forma de energía (por ejemplo «Máxima energía»), las candidatas se toman de cada nivel de energía por turnos, también en cada variante, para que una apertura E7 pueda llegar a las pistas E8–E9 compatibles. «Máxima energía» mantiene la energía alta durante todo el set; no sube poco a poco hasta un pico. La forma se mide sobre al menos tres niveles de energía: si las candidatas solo cubren E7–E8 (por ejemplo «Máxima energía» limitada a los 80), un nivel vale como mucho un tercio del peso de la forma, de modo que el set mantiene tonalidades compatibles en vez de encadenar choques de tonalidad solo por estar un nivel más arriba, y puede quedarse en E7 al principio y al final.

### Background workers for UI responsiveness

Long operations run away from the Qt UI thread:

- Metadata scan runs in a worker thread.
- Playlist recommendation runs in a worker thread.
- The UI disables conflicting actions while work is in progress.
- The UI restores valid controls after completion/failure.
- Scan cancellation is cooperative and safe.

### SQLite persistence

The app persists scanned tracks in an app-owned SQLite database keyed by absolute file path.

The repository upserts by path, so a refresh updates metadata for the same files instead of duplicating records. This is essential for the metadata-improvement loop.

### Settings persistence

App settings store workflow preferences such as:

- Safe export folder.
- Last scan folder.
- **UI language** (Auto / English / Español).

Persisting the last scan folder turns a later scan into a real refresh workflow.

### Internationalization (i18n)

The Qt-free desktop shell renders its labels from the renderer's own string tables. The Python core keeps the language preference in `UiSettings.language` (`""` = auto from the system locale, `"en"`, `"es"`) and reports the effective value back to the shell.

There is no translation toolchain in this repository. The `translations/*.ts` sources and the `assets/translations/*.qm` bundles ship with the 2.2.0 tree and are neither compiled nor loaded by the current code (historical: the Qt translator workflow was removed with the Qt desktop in `4e31a3a`).

### Serato crate generation

XfinAudio builds deterministic Serato crate bytes using a supported TLV subset:

- Version record.
- Ordered track records.
- UTF-16BE path payloads.
- Validation against expected ordered paths.

Crate writes require explicit confirmation, create backups when replacing existing targets, and can be rolled back.

### Export explainability

The app can export deterministic playlist artifacts:

- JSON recommendation export.
- CSV playlist export.
- M3U playlist export.
- JSON quality report export.
- JSON and CSV DJ Readiness report export.

The JSON recommendation includes the explanation model so reviewers can inspect not just the playlist, but why each transition exists.

## Application features

### Desktop library management

- Choose folder.
- Scan metadata.
- Cancel scan.
- Load saved library on startup.
- Persist last scan folder.
- Show complete/incomplete counts.
- Show refresh delta after re-scan.
- Filter by metadata status.
- Filter by missing required field.
- Search by song title.
- Sort columns (double-click header).
- Reorder columns (drag header).
- Display title, artist, BPM, key, energy, **duration**, missing fields, genre, tags/subgenre, status, and path.

### Recommendation workflow

- Requires selecting at least one complete track.
- Supports selected start track.
- Supports multiple selected tracks as opening manual order.
- Uses only complete tracks for recommendations.
- Preserves DJ-selected controls.
- Narrows candidates for interactive desktop speed.
- Applies selected strategy profile.
- Supports DJ Prep Copilot intent planning with comparable Safe, Balanced, and Adventurous variants.
- Shows a desktop Prep Copilot comparison panel with variant readiness, track count, warnings, target track count, and genre focus controls.
- Color-codes Prep Copilot readiness cells, supports double-click to apply a variant quickly, and shows the applied variant near export controls.
- Applies the selected Prep Copilot variant into the main review, DJ Readiness, transition review, and Serato export flow.
- Exports applied Prep Copilot variants to non-overwriting Serato crates grouped by strategy and variant.
- Previews the exact Serato export destination, track count, variant, write behavior, and readiness before writing a crate.
- Writes DJ Readiness JSON/CSV sidecar reports next to every exported Serato crate for auditability.
- Shows recent Serato export history with crate, readiness JSON, and readiness CSV paths.
- Runs recommendation off the UI thread.
- Shows ordered output and transition scores.

### Review and quality workflow

- Transition review table.
- Key score.
- BPM score.
- Energy score.
- Tag score.
- Final score.
- Human-readable warnings.
- Quality summary with track count, transition count, average score, and warning count.
- DJ Readiness status: `Ready`, `Needs Review`, or `Blocked`.
- DJ Readiness check panel with `Check`, `Status`, and `Detail` columns, plus color-coded status badges.
- DJ Readiness report export to JSON and CSV in the configured safe export folder for audit and prep handoff.
- Operational blockers for impossible BPM jumps, missing required metadata, and unresolved Serato paths.
- Serato round-trip validation after export: crate bytes must match the plan and referenced files must resolve on disk.
- Export guidance that tells the DJ to inspect results before Serato export.

### DJ software export workflow

- Detects usable Serato libraries from home and mounted volumes.
- Chooses the Serato library that best matches the playlist track paths.
- Prefers the correct volume root for external-drive libraries.
- Converts absolute macOS paths into Serato crate-relative paths.
- Exports generated recommendations into strategy-grouped crates for Serato.
- Exports complete/incomplete metadata worklists for Serato.
- Exports Missing BPM, Missing Key, and Missing Energy worklists for Serato.
- Exports to **Rekordbox XML**, **Traktor NML**, and **VirtualDJ list XML**.
- Keeps export history visible in the app.
- Avoids overwriting generated crates by timestamp and uniqueness suffix.

### Audio preview

- Built-in audio player using Qt Multimedia.
- Play/pause per track directly from the library table.
- Single-player coordination: starting a new preview stops the current one.
- Volume control persisted in settings.
- Automatic cleanup on track change or app close.

### Playlist persistence

- Save generated playlists to an app-owned SQLite database.
- Browse, rename, and delete saved playlists via the **My Playlists** screen.
- Drag-and-drop playlist editor: reorder tracks, add from library, remove by selection.
- Re-export saved playlists to any supported DJ software.

### Multi-software export

- Export playlists to **Serato**, **Rekordbox**, **Traktor**, and **VirtualDJ**.
- Software selector in the export screen with dynamic button labels.
- Rekordbox: `DJ_PLAYLISTS` 1.0.0 XML with track metadata.
- Traktor: NML v19 with collection entries and playlist nodes.
- VirtualDJ: `VirtualFolder` XML with artist-title entries.
- Backward-compatible: Serato remains the default path.

### Live Assistant mode

- Performance view for booth use: **Now Playing**, **Next Suggestions**, **Set History**.
- Candidate risks are computed from the current local session and known metadata. No playback detection or automatic beat/cue tracking.
- One-click loading of next track into the suggestion pipeline.
- Keyboard shortcuts: `Esc` to clear, `Space` to load next, `1`/`2`/`3` to accept suggestions.

### Settings and localization

- **Settings dialog** with language selector (Auto / English / Español).
- **Safe export folder** configuration.
- **Library info** showing scan folder and track counts.
- Language change requires app restart and prompts accordingly.

### Safety and release workflow

- Read-only metadata scanning; default-enabled loudness automatically writes its own loudness tag and leaves comments untouched (see scan warning above).
- Other writes are limited to app-owned database/settings/exports and explicit user-requested exports.
- Serato crate write planning before write.
- Confirmed crate writes only.
- Backup when replacing an existing crate.
- Validation after write.
- Rollback support.
- Automated release/readiness checks.
- Explicit manual desktop QA requirement.

## Recommendation strategies

| Strategy | Intent | Main behavior |
|---|---|---|
| `harmonic_journey` | Smooth harmonic travel. | Prioritizes Camelot compatibility while keeping BPM and energy smooth. |
| `warmup` | Controlled opening section. | Focuses on lower-to-mid energy tracks and ascending energy. |
| `build` | Gradually lift the room. | Prefers rising energy while still considering harmonic/BPM/tag quality. |
| `peak_time` | High-energy section. | Filters toward energy 7-10 and sorts by stronger energy. |
| `chill` | Lower-intensity sequence. | Prefers lower energy and BPM up to 118. |
| `same_energy` | Stable intensity band. | Heavily weights energy and keeps a stable energy profile. |
| `same_vibe` | Shared genre/tag feel. | Heavily weights genre/tag overlap and falls back when vibe metadata is unavailable. |
| `same_color` | Cohesive timbre. | Maximizes spectral color similarity while retaining harmonic, BPM, energy, and tag components. |

## DJ software export model

XfinAudio supports exporting to **Serato**, **Rekordbox**, **Traktor**, and **VirtualDJ**.

### Serato crates

XfinAudio does not mutate live Serato database V2 files. It writes Serato crate files under `_Serato_/Subcrates`.

The app uses an explicit safe export/backup/validation flow:

1. Build a dry-run export plan.
2. Validate the destination is a `_Serato_` folder with `Subcrates`.
3. Convert track paths to the correct crate-relative form.
4. Build deterministic crate bytes.
5. Require explicit write confirmation.
6. Backup any existing target crate.
7. Write the crate.
8. Validate the bytes written match the plan.
9. Provide rollback action.

Generated playlist crates are not overwritten every time. They are timestamped and grouped by strategy.

Metadata worklist crates are also timestamped and grouped by purpose.

### Rekordbox, Traktor, and VirtualDJ

For non-Serato targets, XfinAudio writes standard XML files in the format expected by each platform:

- **Rekordbox**: `DJ_PLAYLISTS` 1.0.0 XML with track metadata (Title, Artist, BPM, Key, Energy, Genre).
- **Traktor**: NML v19 XML with collection entries and playlist nodes.
- **VirtualDJ**: `VirtualFolder` XML with `song` entries using `artist - title` format.

These exports follow the same strategy-grouped, timestamped, non-overwriting convention as Serato crates. The DJ selects the target software from a dropdown in the export screen.

## Project status

- **Author and maintainer:** [Freddy Molina](https://github.com/FmBlueSystem) — [BlueSystem.io](https://bluesystem.io), Audio Division.
- License posture: full open source under GPL-3.0-only. See `LICENSE` and `docs/open-source-license.md`.
- Distribution model: XfinAudio ships as an installable Python package (source/wheel). Users install it with `pip`, `pipx`, or `uv tool` and the dependency resolver fetches mutagen from PyPI under its own license (Qt/PySide6 is no longer a dependency of XfinAudio).
- **macOS .app bundle**: built by `packaging/macos/build.py` around the Electron shell and the frozen headless core (the Qt/PyInstaller app path was removed together with Qt). Unsigned bundles work for personal use; signed/notarized distribution requires Apple Developer ID and separate legal review.
- **Test suite**: run `uv run pytest -q` for current status. Strict TDD is enforced for behavior-changing changes.
- Target platform: macOS, Python 3.12 or newer. Current AI workflow evidence includes Linux/offscreen tests; it does not certify native macOS interaction, installation or real Serato import.
- Historical manual QA does not certify this 2.3.1 candidate. Real NaN credentials/provider behavior and musical listening quality still require separate validation; check CI for the exact commit under review.
- Publication checklist: follow `docs/repository-publication-checklist.md` before turning a local tree into a public source repository.

## Safety posture and non-goals

XfinAudio has these write boundaries:

- It does not mutate audio files outside loudness tag writing. Default-enabled loudness analysis also writes its own loudness tag, never comment or description fields; there is no separate write switch.
- It does not render, mix, time-stretch, pitch-shift, or analyze waveforms.
- It does not perform BPM detection, beat tracking, or cue/phrase detection.
- Its only key analysis is the advisory key cross-check (essentia), which never replaces, overrides, or writes the Mixed In Key key; it only warns and lowers harmonic confidence (see [`docs/key-doubt-warning.md`](docs/key-doubt-warning.md)). No other key detection is in scope.
- It does not mutate live Serato database V2 files.
- Other writes are limited to app-owned database, settings, and export files, plus explicit user-requested exports.
- Serato crate writes are only through the explicit safe export/backup/validation flow documented in the project.

Non-goals:

- Replacing Serato DJ Pro.
- Replacing Mixed In Key.
- Replacing the DJ's ears or experience.
- Auto-generating a final set without review.
- Editing audio files.
- Publishing a signed macOS binary before signing, notarization, dependency-license review, and manual QA are complete.

## Install

XfinAudio ships as a Python package, not as a signed binary. Install it from the repository into your own environment (no PyPI account or Apple Developer ID required):

```bash
uv add git+https://github.com/FmBlueSystem/XfinAudio.git
# or
pip install git+https://github.com/FmBlueSystem/XfinAudio.git
```

The package provides the Python core and its JSON-lines headless server:

```bash
python -m xfinaudio.headless --data-dir /absolute/path/to/data
```

It declares no console script, so there is no `xfinaudio` command to run. The desktop experience is the Electron shell; follow the [desktop source guide](desktop-electron/README.md).

### Building a macOS .app bundle (optional)

The native arm64 candidate is assembled by the owner-gated recipe in `packaging/macos/`: it needs an exact source seal, a trusted FFmpeg closure manifest and a green gate report for the packaged commit, so there is no one-command local build. Read [packaging/macos/README.md](packaging/macos/README.md) and the [packaging strategy](docs/packaging-strategy.md) first. The Qt-era PyInstaller spec and its smoke script were removed in 2.3.0.

#### Downloaded apps and release status

The current source/AI verification is not a new signed or notarized `.app`/DMG.
For an existing binary, check its source, version and release notes before
opening it. An unsigned build can trigger Gatekeeper; bypassing a warning does
not establish safety or compatibility. See [packaging strategy](docs/packaging-strategy.md)
for the signing/notarization and manual QA requirements.

PyPI is not the current release channel. Install from the repository or a
verified release artifact, and consult the exact revision's release evidence.

## Quick start for development

Requirements: Python 3.12 and `uv`.

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

Launch the local desktop shell for manual QA:

```bash
uv venv --python 3.12 .venv-headless
uv pip sync --python .venv-headless/bin/python desktop-electron/requirements-headless.txt
cd desktop-electron
npm ci
XFIN_PYTHON="$(cd .. && pwd)/.venv-headless/bin/python" XFIN_DATA_DIR="$(mktemp -d -t xfinaudio-next.XXXXXX)" npm start
```

The [desktop source guide](desktop-electron/README.md) documents the recipe, the isolated data directory and the Node suite, which runs separately from `pytest`.

## Release gates

Before any release claim, run the automated gates and record the manual gates described in `docs/release-readiness-smoke.md`:

```bash
uv run python scripts/release_gate_check.py --run
```

The runner already includes the release-readiness smoke check, the type check, the lint and format checks and the publication hygiene gates; running them again separately only repeats work.

Manual desktop QA is still required for real user workflows. Signed macOS `.app`/DMG redistribution requires Apple Developer ID, notarization, and separate legal review for binary redistribution.

## Trademarks

XfinAudio is an independent project and is not affiliated with, endorsed by, or sponsored by any third-party companies whose products or trademarks are referenced.

- **Mixed In Key** is a trademark of Mixed In Key LLC.
- **Serato**, **Serato DJ Pro**, and related marks are trademarks or registered trademarks of Serato Limited.
- **Camelot**, **Camelot Wheel**, and **Camelot System** are trademarks of Mixed In Key LLC.
- **Open Key Notation** is an open standard.

All other trademarks, service marks, and brand identifiers referenced are the property of their respective owners.

## License and dependency caveats

Source code is distributed under GPL-3.0-only. Redistribution must comply with GPLv3 and third-party dependency obligations.

No legal advice or legal clearance is implied by this repository documentation. Binary/app bundle redistribution needs legal review for mutagen and other third-party dependencies; Qt/PySide6 is no longer a dependency of XfinAudio. See `NOTICE.md`, `docs/open-source-license.md`, and `docs/third-party-license-inventory.md`.

---

# Español

## El dolor que XfinAudio viene a resolver

Una biblioteca DJ puede tener miles de canciones con metadata parcialmente útil: BPM, Camelot key, energía, género, subgénero, mood, tags, edits, versiones y campos propios de distintas herramientas. El problema real no es solamente tener música; el problema real es convertir esa biblioteca en una secuencia que tenga sentido musical en cabina.

Dolores comunes del flujo DJ:

| Dolor | Qué pasa sin una herramienta dedicada | Cómo ayuda XfinAudio |
|---|---|---|
| La biblioteca es demasiado grande | El DJ navega por memoria, pierde tiempo y repite siempre los mismos tracks. | XfinAudio persiste la biblioteca escaneada, agrega búsqueda, filtros, columnas ordenables y pools de candidatos enfocados. |
| La compatibilidad armónica se olvida bajo presión | Un track puede parecer correcto por género pero chocar por tonalidad. | La app puntúa transiciones compatibles por Camelot y muestra advertencias de key. |
| Los saltos de BPM pueden ser imposibles | Una secuencia puede saltar de 102 BPM a 122 BPM y romper la mezcla. | Las transiciones generadas tienen una regla máxima de 3% de diferencia de BPM entre canciones adyacentes. |
| El género/vibe puede no coincidir aunque BPM y key sí | Una transición técnicamente compatible puede sentirse mal. | Género, subgénero, mood y tags entran en el score y en las advertencias. |
| Completar metadata es tedioso | El DJ no siempre sabe qué canciones necesitan BPM, key o energía. | XfinAudio separa completas/incompletas y exporta worklists de Missing BPM, Missing Key y Missing Energy a Serato. |
| Exportar a Serato puede ser confuso | Es fácil escribir en una ruta incorrecta o reemplazar el mismo crate una y otra vez. | La app escribe crates no destructivos, agrupados por estrategia, dentro de `Subcrates` y con nombres compatibles con Serato. |
| Las recomendaciones caja negra no son confiables | Un DJ no debería aceptar una playlist generada sin entenderla. | Cada transición muestra scores, explicaciones y warnings antes de exportar. |

La idea es simple: XfinAudio reduce fricción en la preparación sin quitarle control musical al DJ. El humano dirige. La app ayuda a inspeccionar, ordenar, explicar y mejorar la biblioteca.

Desarrollado por **Freddy Molina** en **[BlueSystem.io](https://bluesystem.io)** — División de Audio.

## Qué hace XfinAudio

XfinAudio escanea metadata existente, guarda records normalizados, genera recomendaciones determinísticas de playlists, explica la calidad de las transiciones y exporta artefactos de playlist.

Principio central:

> Metadata primero, control DJ siempre. Revisa la advertencia de escritura de loudness antes de escanear.

Alcance actual:

- App desktop local: Qt/PySide6 ya no es una dependencia de XfinAudio; la aplicación Electron es el único runtime de escritorio.
- Paquete Python 3.12 distribuido desde source/wheel.
- Escaneo read-only con mutagen.
- Parser orientado a metadata de Mixed In Key.
- Persistencia SQLite para la biblioteca escaneada.
- Recomendación por estrategias.
- Scoring explicable por transición.
- Exportación a Serato crate y worklists para completar metadata.
- **Localización en inglés y español** con selección de idioma y reinicio; algunos controles todavía aparecen en inglés.
- **Columna de duración** leída desde los headers de los archivos de audio.
- **Badges de color espectral** (RED/GREEN/BLUE/MIXED) computados desde bandas de frecuencia de audio y mostrados en la tabla de librería.
- **Completado lazy de color espectral** — el scan de metadata devuelve tracks inmediatamente; los colores se completan en segundo plano.
- **Control de Spectral Cohesion** — un slider en Build Playlist que hace que tracks adyacentes prefieran colores espectrales similares.
- **Estrategia Same Color** — maximiza la similitud de color espectral para un timbre cohesionado.
- **Ícono personalizado** para dock de macOS y bundles PyInstaller.
- **Audio preview integrado** — reproducir tracks directamente desde la tabla de librería sin salir de la app.
- **Persistencia de playlists** — guardar, editar, renombrar y re-exportar playlists desde la pantalla "My Playlists".
- **Exportación multi-software** — exportar playlists a Rekordbox XML, Traktor NML y VirtualDJ list XML además de Serato crates.
- **Modo Live Assistant** — guía manual de sesión con candidatos puntuados localmente, validación e historial de set.
- Manual desktop QA obligatorio antes de cualquier claim de release.

Para conceptos de harmonic scoring, movimientos Camelot, intención de estrategias y no-objetivos actuales, ver [docs/harmonic-mixing.md](docs/harmonic-mixing.md).

## IA opcional y control local

La integración NaN (Nan Builders) hace peticiones reales al proveedor cuando la
configuras, la activas y solicitas una acción. Los tests usan respuestas sintéticas;
no demuestran disponibilidad ni calidad del proveedor real. El motor local
conserva la selección y el orden de pistas, las puntuaciones, la validación y la
exportación. Los comentarios generados deben contrastarse con los hechos visibles.

| Flujo | IA opcional | Control local y revisión |
|---|---|---|
| Biblioteca | Interpreta género, BPM, tonalidad y energía | Revisa los filtros editables antes de aplicar; los datos ausentes siguen ausentes |
| Crear | Interpreta duración, estilo y restricciones | Confirma lo entendido, genera variantes locales y elige una por separado |
| Revisar | Explica transiciones y riesgos calculados | Los hechos y las propuestas de reemplazo son locales; el comentario no cambia el set |
| Mis playlists | Busca/compara candidatos con IDs anónimos y agregados | Búsqueda, descripciones y comparación locales; borrar exige confirmación |
| Editor | Interpreta peticiones de duración o energía | Vista previa → aplicar al borrador → guardar; respeta bloqueos y exclusiones |
| Metadatos | Explica campos ausentes y prioridades | No inventa valores ni escribe etiquetas |
| Live | Comenta candidatos puntuados localmente | La pista actual se indica manualmente; no reordena ni detecta reproducción |
| Ajustes | Configuración y prueba de conexión explícitas | No hay campo para pegar claves; abrir Ajustes no envía nada |

La IA está **desactivada por defecto**. Sigue la [configuración segura de IA](docs/ai-settings.md#configuración-segura-en-español),
revisa el destinatario y los datos compartidos y autoriza la acción concreta.
Si activas la **autorización automática** en Ajustes, cada consulta preparada se
envía sin repetir el diálogo de confirmación del sistema; puedes revertirlo
cuando quieras en Ajustes.
Nunca se envía audio. Biblioteca y Editor comparten peticiones; Mis playlists,
agregados anónimos; Metadatos y Live, hechos calculados. Crear y Revisar muestran
su contexto específico. No escribas datos privados ni credenciales en las consultas.

Sin conexión puedes usar filtros, planificación y revisión locales, editar
playlists, consultar faltantes, guiar una sesión Live manual y **exportar
directamente a Serato de forma determinística**. Un error de IA permite configurar,
cancelar o reintentar explícitamente; cancelar no retira lo ya enviado al proveedor.
Serato conserva vista previa, confirmación, copias y validación. La IA no escribe
crates ni modifica la base Serato V2 activa.

Consulta [flujos, privacidad y ejemplos](docs/ai-workflows.md#ejemplos-para-revisar).

## Flujo DJ principal

### 1. Preparar metadata fuera de XfinAudio

XfinAudio espera que el DJ prepare metadata usando herramientas existentes, especialmente Mixed In Key y Serato.

Campos importantes:

- Título
- Artista
- BPM
- Camelot key
- Nivel de energía
- Género
- Tags / subgénero / mood / metadata tipo DJ zone
- **Duración** (leída automáticamente desde los headers del archivo)

XfinAudio no detecta BPM desde la forma de onda y siempre usa la tonalidad de Mixed In Key. Lee metadata que ya existe; el único análisis de tonalidad sobre el audio es el control de tonalidad orientativo descrito en [`docs/key-doubt-warning.md`](docs/key-doubt-warning.md).

### 2. Escanear la carpeta de música

La app escanea recursivamente archivos soportados:

- `.aif`
- `.aiff`
- `.flac`
- `.m4a`
- `.mp3`
- `.wav`

La lectura inicial de metadata es de solo lectura. La etapa automática de loudness
es la excepción: su ajuste está activado por defecto, controla conjuntamente el
análisis y la escritura automática de tags, y escribe el volumen solo en su propia
etiqueta, sin cambiar nunca los campos de comentario o descripción.
No existe un interruptor separado para la escritura de tags.

El volumen se guarda solo en su propia etiqueta: `XFINAUDIO_LOUDNESS` (comentario
Vorbis de FLAC), `TXXX:XFINAUDIO_LOUDNESS` (ID3 en MP3/WAV/AIFF) y el átomo libre
`----:com.bluesystemio.xfinaudio:XFINAUDIO_LOUDNESS` (M4A). Los campos de comentario y
descripción —FLAC COMMENT/DESCRIPTION, frames ID3 COMM, MP4 ©cmt/desc— no se escriben
ni se modifican. Los archivos procesados por versiones anteriores, que pusieron una
línea de loudness en el comentario, la conservan: no se borra ni se restaura, y su
volumen se sigue leyendo desde la etiqueta estructurada que esas versiones también
escribieron. Para detener toda escritura de tags, desactiva **Activar análisis de
sonoridad** (Enable loudness analysis) en Ajustes. Esta escritura
de tags no modifica las muestras de audio.

**Validez del resultado de loudness:** si una entrada medible dura menos de 60
segundos, el estado parcial `too_short` conserva LUFS integrado y true peak válidos,
pero omite LRA. No permite escribir el comentario/tags automáticos completos de
tres métricas. Las entradas de al menos 60 segundos siguen siendo elegibles si
superan las demás validaciones. Una entrada bajo el umbral sin sonoridad integrada
medible se rechaza; no se acepta un valor de piso como medición LUFS real. Los
resultados guardados con esquemas antiguos de caché/tags requieren nuevo análisis
antes de considerarse completos y confiables.

Es una **política conservadora de completitud de LRA** de XfinAudio. [EBU Tech 3341,
§2.4, p.6](https://tech.ebu.ch/docs/tech/tech3341.pdf#page=6) pide indicar que LRA aún
no es estable durante los primeros 60 segundos; XfinAudio decide omitir ese LRA
del perfil completo. No significa que LUFS necesite 60 segundos ni que todos los
clips cortos sean imposibles de medir. Las pruebas sintéticas recorren el código
real con FFmpeg; no constituyen certificación oficial, QA nativa macOS ni escucha musical.

Durante el scan, la app:

- Lee tags usando mutagen.
- Normaliza metadata de Mixed In Key.
- Marca cada track como `complete` o `incomplete`.
- Registra qué campos obligatorios faltan.
- Persiste resultados en SQLite propio de la app.
- Muestra progreso para mantener la UI responsive.
- Permite cancelar de forma cooperativa y segura.

### 3. Navegar y filtrar la biblioteca

La app carga la biblioteca guardada al iniciar. Si existe una carpeta escaneada previamente, la restaura para que el siguiente scan funcione como refresh.

La navegación incluye:

- Búsqueda por canción.
- Ordenamiento por columnas (doble-click en header).
- Reordenamiento de columnas (drag en header).
- Filtro por estado completo/incompleto.
- Filtro por campo faltante: BPM, Key y Energy.
- Columna visible de Missing.
- Columnas de Genre y Tags/Subgenre.
- **Columna de Duration** (formateada como `M:SS`).
- Selección segura por path aunque haya sorting/filtering.

### 4. Seleccionar una o varias canciones ancla

La generación de playlist está intencionalmente anclada por la intención del DJ.

- Una canción completa seleccionada se convierte en el inicio de la playlist.
- Varias canciones completas seleccionadas se convierten en el orden manual inicial.
- Las canciones incompletas se excluyen de recomendaciones.
- Las canciones seleccionadas se preservan mientras la app construye alrededor.

Esto es clave: XfinAudio no debería inventar un set ignorando el punto de partida del DJ.

### 5. Elegir una estrategia

El DJ elige una estrategia como `harmonic_journey`, `warmup`, `build`, `peak_time`, `chill`, `same_energy`, `same_vibe` o `same_color`.

Cada estrategia cambia pesos, filtros o intención de ordenamiento.

### 6. Revisar antes de exportar

Después de recomendar, la app muestra:

- Tracks ordenados.
- Estrategia usada.
- Score de transición entre canción y canción.
- Key score.
- BPM score.
- Energy score.
- Tag score.
- Final score.
- Warnings.
- Resumen de calidad.

El DJ debe revisar esto antes de exportar. No es automatización ciega.

### 7. Previsualizar tracks antes de exportar (opcional)

Usar el reproductor integrado para escuchar tracks directamente desde la tabla de librería. Click en el botón de play de cualquier fila para previsualizar. El reproductor coordina para que solo suene un track a la vez, y el volumen se persiste entre sesiones.

### 8. Guardar la playlist (opcional)

Si la playlist debe conservarse para más tarde, usar la pantalla **My Playlists** para guardarla con un nombre personalizado. Las playlists guardadas se pueden reabrir, editar vía drag-and-drop, renombrar o eliminar. También se pueden re-exportar a cualquier software DJ soportado sin regenerar.

### 9. Exportar a software DJ

XfinAudio exporta a **Serato**, **Rekordbox**, **Traktor** y **VirtualDJ**.

Elegir el software objetivo desde la pantalla de export. Cada exporter produce el formato nativo esperado por la plataforma objetivo:

- **Serato**: crate files bajo `_Serato_/Subcrates` con jerarquía `%%`.
- **Rekordbox**: XML `DJ_PLAYLISTS` 1.0.0.
- **Traktor**: NML v19 con collection y playlist nodes.
- **VirtualDJ**: XML `VirtualFolder` con entradas artist-title.

Todas las exportaciones son agrupadas por estrategia, con timestamp y no destructivas.

Ejemplo lógico en Serato:

```text
XfinAudio
└── Build
    └── 20260606-030500 - build - Stayin Alive - 2 tracks
```

Archivo real bajo `Subcrates`:

```text
XfinAudio%%Build%%20260606-030500 - build - Stayin Alive - 2 tracks.crate
```

### 10. Mejorar metadata y refrescar

XfinAudio también exporta worklists de metadata:

```text
XfinAudio%%Metadata%%Incomplete%%...
XfinAudio%%Metadata%%Missing BPM%%...
XfinAudio%%Metadata%%Missing Key%%...
XfinAudio%%Metadata%%Missing Energy%%...
```

Loop esperado:

1. Filtrar por `Incomplete` o por un campo faltante específico.
2. Exportar el crate de worklist a Serato.
3. Completar la metadata faltante en Serato u otra herramienta.
4. Volver a XfinAudio.
5. Hacer click en `Scan Metadata` sobre la misma carpeta.
6. Confirmar el delta: incompletas antes → incompletas después; cantidad corregida.

## Técnicas usadas

### Arquitectura metadata-first

XfinAudio es deliberadamente metadata-first. Evita meterse en DSP/audio analysis caro, lento o fuera de alcance legal, y se concentra en los campos que los DJs ya administran. La única excepción es el control de tonalidad orientativo (essentia), que nunca reemplaza, corrige ni escribe la tonalidad de Mixed In Key: solo avisa y baja la confianza armónica (ver [`docs/key-doubt-warning.md`](docs/key-doubt-warning.md)).

Lee:

- BPM desde tags comunes de BPM.
- Camelot key desde campos tipo Mixed In Key, campos estándar de key o fallback en el título.
- Energy desde campos tipo Mixed In Key, grouping, publisher/comment o fallback en el título.
- Genre desde tags estándar.
- Tags desde genre, mood, subgenre, DJ zone y genre category.
- **Duración desde headers de audio** (`info.length` de mutagen), formateada como `M:SS`.

### Contrato de parsing Mixed In Key

El parser normaliza diccionarios de tags crudos en un modelo estable:

```text
TrackRecord
├── title
├── artist
├── bpm
├── camelot_key
├── energy_level
├── duration
├── genre
├── tags
├── metadata_status
├── missing_required_fields
├── source_fields
└── raw_metadata
```

Un track es completo solamente cuando tiene BPM, Camelot key y energy. La duración se muestra pero no es requerida para completitud.

### Scoring determinístico por transición

Cada transición se puntúa con componentes transparentes:

| Componente | Qué mide |
|---|---|
| Harmonic score | Compatibilidad Camelot entre track izquierdo y derecho. |
| BPM score | Distancia porcentual de BPM usando curva fuzzy. |
| Energy score | Distancia entre niveles de energía estilo Mixed In Key. |
| Tag score | Overlap entre género, subgénero, mood y tags. |

El score final es un promedio ponderado de los componentes disponibles. Si falta metadata obligatoria, la app emite warnings en vez de fingir confiabilidad.

### Lógica armónica Camelot

La capa armónica parsea keys como `11B`, valida el rango Camelot y puntúa movimientos musicalmente razonables. También soporta normalización por pitch/key shift durante el scoring, permitiendo evaluar una transición como si uno de los lados estuviera desplazado por semitonos.

Esto importa porque un ajuste de pitch/key puede volver viable una transición aunque las keys originales parezcan menos compatibles.

### Regla BPM: máximo 3% entre canciones generadas adyacentes

Las canciones generadas adyacentes se filtran para que una transición no supere el 3% de diferencia de BPM.

Esta regla existe porque el score BPM no alcanza por sí solo. Una secuencia puede verse bien en promedio pero contener un salto local imposible. XfinAudio elimina tracks generados que rompen esa regla y reporta warning.

Los anchors/órdenes seleccionados manualmente por el DJ siguen siendo controles respetados; la regla protege la continuidad generada.

### Temas de tempo variable («BPM variable»)

El escaneo lee la grilla de beats propia de Serato (`SERATO_BEATGRID`, archivos FLAC/Vorbis) sin escribir nada. Si la grilla tiene más de un marcador y la velocidad de sus tramos cambia más de un 2 % (del más lento al más rápido, respecto de la mediana), la velocidad cambia de verdad dentro del tema (pasa mucho con música tocada en vivo) y su BPM único no es exacto. Serato también agrega marcadores por pequeños desvíos, que siguen contando como tempo fijo: en la biblioteca del autor se marcan 3 828 de 10 370 temas con grilla, en lugar de 8 182 contando solo marcadores. Ese tema muestra «BPM variable» junto a su BPM en la biblioteca, el editor de listas y el buscador del tema de apertura.

Un par con un tema de tempo variable se mantiene: a su diferencia de BPM se le restan 2 puntos, tanto en el puntaje de BPM como en la regla del 3% de arriba (puede quedar hasta a un 5%), y la transición lleva el aviso «Tempo variable…». Los pares de tempo fijo puntúan y pasan la regla exactamente igual que antes.

Límites: el `BEATGRID` de Mixed In Key guarda un solo tempo y no marca el tema; los MP3/AIFF guardan la grilla de Serato en una etiqueta ID3 binaria que el escaneo no conserva, así que nunca muestran «BPM variable». Una biblioteca ya existente no muestra marcas, o conserva las marcas anteriores por cantidad de marcadores, hasta que se vuelve a escanear una vez con esta versión. Ver `docs/bpm-variable-and-review.md` para la medición del umbral.

Para revisar los temas en que el BPM de Mixed In Key y el de la grilla de Serato no coinciden por doble/mitad (proporción 2 con margen del 2%) o por 2/3-3/2 (proporción 1,5 con margen del 2%), usa la lista de solo lectura:

```bash
python -m xfinaudio.headless.bpm_review --data-dir "<carpeta de datos de XfinAudio>" --output revisar-bpm.csv
```

Muestra los dos BPM, la proporción, la cantidad de marcadores de Serato y la ruta del archivo. Abre la base de datos solo para leer y no escribe etiquetas en los archivos de música; el único archivo que escribe es el CSV indicado con `--output`. `--output` es opcional (sin esa opción la lista se muestra en pantalla); el archivo no debe existir, así que el comando nunca reemplaza un archivo, y rechaza los archivos de la base de datos de la biblioteca. Ver `docs/bpm-variable-and-review.md`.

Para listar datos de la biblioteca que conviene corregir a mano (artistas casi iguales, géneros distintos a su carpeta `por_genero/<Género>` y archivos que el análisis de perfiles no puede leer), usa el informe de solo lectura:

```bash
python -m xfinaudio.headless.library_report --data-dir "<carpeta de datos de XfinAudio>" --output informe-biblioteca.csv
```

Muestra un resumen en español y escribe un CSV; como la lista de BPM, abre la base de datos solo para leer, `--output` es opcional y el archivo no debe existir. Ver `docs/library-report.md`.

### Tonalidad dudosa

La tonalidad de Mixed In Key sigue siendo la que vale. Como control aparte, el análisis de perfiles en segundo plano («Completar / reintentar perfiles») también calcula la tonalidad de cada tema con essentia `KeyExtractor` (perfiles `edma` y `bgate`), un tema por vez, alrededor de 1 s por tema, solo leyendo el audio. Una tonalidad es «dudosa» cuando la guardada no coincide con ninguno de los dos cálculos; un tema sin analizar nunca es dudoso. La biblioteca, el editor de listas y el buscador del tema de apertura muestran entonces una marca corta junto a la tonalidad, «8A ⚠ 9A?» (o «⚠ 9A/10B?» si los dos cálculos difieren), en la misma línea para que la fila no crezca; la frase completa «Tonalidad dudosa: otro detector dice 9A» aparece como tooltip al pasar el mouse y es lo que lee el lector de pantalla. En las recomendaciones, un par con una tonalidad dudosa conserva el 75% de su puntaje armónico, nunca se descarta y lleva un aviso. Ver `docs/key-doubt-warning.md`.

### Perfiles de estrategia

Las estrategias son perfiles de política, no prompts aleatorios. Cada estrategia define:

- Nombre.
- Nombre visible.
- Descripción.
- Pesos harmonic/BPM/energy/tag.
- Rango opcional de energía.
- Rango opcional de BPM.
- Tolerancia opcional de energía.
- Hint opcional de ordenamiento.
- Requisito opcional de metadata de vibe.

Eso vuelve la app testeable, explicable y mantenible.

### Reducción de candidatos para velocidad desktop

La app limita el pool interactivo de recomendación para que una biblioteca grande siga siendo usable en UI desktop.

El pool conserva tracks prioritarios seleccionados y luego favorece candidatos compatibles por términos de vibe y cercanía a los anchors. Así evita bloquear la app y mantiene la intención musical del DJ.

### Workers en background para UI responsive

Operaciones largas corren fuera del thread de Qt:

- El scan de metadata corre en un worker thread.
- La recomendación corre en un worker thread.
- La UI deshabilita acciones conflictivas durante el trabajo.
- La UI restaura controles válidos al terminar o fallar.
- La cancelación del scan es cooperativa y segura.

### Persistencia SQLite

La app persiste tracks escaneados en una base SQLite propia, usando el path absoluto como clave.

El repositorio hace upsert por path, así un refresh actualiza metadata de los mismos archivos en vez de duplicar records. Esto es esencial para el loop de mejora de metadata.

### Persistencia de settings

La app guarda preferencias como:

- Carpeta segura de exportación.
- Última carpeta escaneada.
- **Idioma de UI** (Auto / English / Español).

Guardar la última carpeta escaneada convierte el siguiente scan en un refresh real.

### Internacionalización (i18n)

El shell de escritorio sin Qt renderiza sus etiquetas desde sus propias tablas de strings. El core Python conserva la preferencia de idioma en `UiSettings.language` (`""` = auto según el locale del sistema, `"en"`, `"es"`) y reporta el valor efectivo al shell.

No hay toolchain de traducción en este repositorio. Las fuentes `translations/*.ts` y los bundles `assets/translations/*.qm` viajan con el árbol 2.2.0 y el código actual no los compila ni los carga (historical: el flujo del traductor Qt se eliminó con el escritorio Qt en `4e31a3a`).

### Generación de Serato crates

XfinAudio construye bytes determinísticos de Serato crate usando un subset TLV soportado:

- Record de versión.
- Records ordenados de tracks.
- Payload de paths en UTF-16BE.
- Validación contra paths esperados.

La escritura requiere confirmación explícita, crea backup cuando reemplaza un target existente y soporta rollback.

### Export explicable

La app puede exportar artefactos determinísticos:

- JSON de recomendación.
- CSV de playlist.
- M3U.
- JSON de quality report.
- JSON y CSV del DJ Readiness report.

El JSON incluye el modelo de explicación para revisar no solo la playlist, sino por qué existe cada transición.

## Características de la app

### Manejo de biblioteca desktop

- Elegir carpeta.
- Escanear metadata.
- Cancelar scan.
- Cargar biblioteca guardada al iniciar.
- Persistir última carpeta escaneada.
- Mostrar conteo complete/incomplete.
- Mostrar delta luego de refrescar.
- Filtrar por estado de metadata.
- Filtrar por campo obligatorio faltante.
- Buscar por título de canción.
- Ordenar columnas (doble-click en header).
- Reordenar columnas (drag en header).
- Mostrar title, artist, BPM, key, energy, **duration**, missing fields, genre, tags/subgenre, status y path.

### Flujo de recomendación

- Requiere seleccionar al menos un track completo.
- Soporta track inicial seleccionado.
- Soporta múltiples tracks seleccionados como orden manual inicial.
- Usa solo tracks completos.
- Respeta controles del DJ.
- Reduce candidatos para velocidad interactiva.
- Aplica perfil de estrategia.
- Soporta planificación DJ Prep Copilot con variantes comparables Safe, Balanced y Adventurous.
- Muestra un panel desktop Prep Copilot comparando readiness, cantidad de tracks, warnings, target track count y genre focus.
- Colorea las celdas de readiness del Prep Copilot, permite doble-click para aplicar una variante rápido y muestra la variante aplicada cerca de export.
- Aplica la variante Prep Copilot seleccionada al flujo principal de review, DJ Readiness, transición y export Serato.
- Exporta variantes Prep Copilot aplicadas a crates Serato no destructivos agrupados por estrategia y variante.
- Previsualiza destino exacto de export Serato, cantidad de tracks, variante, comportamiento de escritura y readiness antes de escribir el crate.
- Escribe reportes sidecar DJ Readiness JSON/CSV junto a cada crate Serato exportado para auditoría.
- Muestra historial reciente de export Serato con paths de crate, readiness JSON y readiness CSV.
- Corre recomendación fuera del thread de UI.
- Muestra resultado ordenado y scores de transición.

### Flujo de revisión y calidad

- Tabla de transición.
- Key score.
- BPM score.
- Energy score.
- Tag score.
- Final score.
- Warnings legibles.
- Resumen con track count, transition count, average score y warning count.
- Estado DJ Readiness: `Ready`, `Needs Review` o `Blocked`.
- Panel DJ Readiness con columnas `Check`, `Status` y `Detail`, más badges visuales por estado.
- Export del DJ Readiness report a JSON y CSV en la carpeta segura configurada para auditoría y preparación.
- Bloqueos operativos para saltos BPM imposibles, metadata obligatoria faltante y paths que Serato no puede resolver.
- Validación Serato round-trip después de exportar: los bytes del crate deben coincidir con el plan y los archivos referenciados deben existir en disco.
- Guía de exportación para revisar antes de mandar a Serato.

### Flujo de exportación a software DJ

- Detecta bibliotecas Serato utilizables en home y volúmenes montados.
- Selecciona la biblioteca Serato que mejor coincide con los paths de tracks.
- Prefiere el root correcto del volumen externo.
- Convierte paths absolutos de macOS a paths relativos de crate Serato.
- Exporta recomendaciones agrupadas por estrategia a Serato.
- Exporta worklists complete/incomplete a Serato.
- Exporta worklists Missing BPM, Missing Key y Missing Energy a Serato.
- Exporta a **Rekordbox XML**, **Traktor NML** y **VirtualDJ list XML**.
- Muestra historial de exportaciones dentro de la app.
- Evita sobrescribir crates generados mediante timestamp y sufijo único.

### Vista previa de audio

- Reproductor integrado con Qt Multimedia.
- Play/pause por track directamente desde la tabla de librería.
- Coordinación de reproductor único: iniciar una preview nueva detiene la actual.
- Control de volumen persistido en settings.
- Limpieza automática al cambiar de track o cerrar la app.

### Persistencia de playlists

- Guardar playlists generadas en base SQLite propia de la app.
- Navegar, renombrar y eliminar playlists guardadas desde la pantalla **My Playlists**.
- Editor drag-and-drop: reordenar tracks, agregar desde librería, eliminar por selección.
- Re-exportar playlists guardadas a cualquier software DJ soportado.

### Exportación multi-software

- Exportar playlists a **Serato**, **Rekordbox**, **Traktor** y **VirtualDJ**.
- Selector de software en la pantalla de export con labels dinámicos.
- Rekordbox: XML `DJ_PLAYLISTS` 1.0.0 con metadata de tracks.
- Traktor: NML v19 con entradas de colección y nodos de playlist.
- VirtualDJ: XML `VirtualFolder` con entradas artist-title.
- Retrocompatible: Serato sigue siendo el path por defecto.

### Modo Live Assistant

- Vista de performance para uso en cabina: **Now Playing**, **Next Suggestions**, **Set History**.
- Riesgos calculados con la sesión local y la metadata conocida. No detecta la reproducción ni sigue beats o cues automáticamente.
- Carga con un click del siguiente track al pipeline de sugerencias.
- Atajos de teclado: `Esc` para limpiar, `Space` para cargar siguiente, `1`/`2`/`3` para aceptar sugerencias.

### Ajustes y localización

- **Diálogo de Ajustes** con selector de idioma (Auto / English / Español).
- **Carpeta segura de exportación** configurable.
- **Información de biblioteca** mostrando carpeta escaneada y conteos de tracks.
- El cambio de idioma requiere reiniciar la app y muestra el prompt correspondiente.

### Seguridad y release

- Lectura de metadata de solo lectura; loudness, activado por defecto, escribe automáticamente su propia etiqueta de volumen y no toca los comentarios (ver advertencia anterior).
- Las demás escrituras se limitan a base/settings/export propios y exportaciones solicitadas explícitamente.
- Plan de Serato crate antes de escribir.
- Escritura confirmada únicamente.
- Backup si reemplaza un crate existente.
- Validación post-write.
- Soporte de rollback.
- Checks automáticos de release/readiness.
- Manual desktop QA explícitamente requerido.

## Estrategias de recomendación

| Estrategia | Intención | Comportamiento principal |
|---|---|---|
| `harmonic_journey` | Viaje armónico suave. | Prioriza compatibilidad Camelot manteniendo BPM y energía suaves. |
| `warmup` | Apertura controlada. | Enfoca tracks de energía baja/media y subida progresiva. |
| `build` | Levantar la pista gradualmente. | Prefiere energía ascendente considerando harmonic/BPM/tag. |
| `peak_time` | Momento de alta energía. | Filtra hacia energía 7-10 y ordena por energía fuerte. |
| `chill` | Secuencia más baja/introspectiva. | Prefiere menor energía y BPM hasta 118. |
| `same_energy` | Intensidad estable. | Pesa fuerte la energía y mantiene una banda estable. |
| `same_vibe` | Género/tag compartido. | Pesa fuerte el overlap de género/tags y hace fallback si falta metadata de vibe. |
| `same_color` | Timbre cohesionado. | Maximiza la similitud de color espectral manteniendo componentes armónicos, BPM, energía y tags. |

## Modelo de exportación a software DJ

XfinAudio soporta exportación a **Serato**, **Rekordbox**, **Traktor** y **VirtualDJ**.

### Crates Serato

XfinAudio no modifica live Serato database V2 files. Escribe archivos Serato crate bajo `_Serato_/Subcrates`.

La app usa un explicit safe export/backup/validation flow:

1. Construir un plan dry-run.
2. Validar que el destino sea una carpeta `_Serato_` con `Subcrates`.
3. Convertir paths a formato relativo correcto para crate.
4. Construir bytes determinísticos de crate.
5. Requerir confirmación explícita de escritura.
6. Hacer backup si existe un crate target.
7. Escribir el crate.
8. Validar que los bytes escritos coinciden con el plan.
9. Informar acción de rollback.

Los crates generados de playlist no se reemplazan cada vez. Se agrupan por estrategia y timestamp.

Los crates de worklist de metadata también se agrupan por propósito y timestamp.

### Rekordbox, Traktor y VirtualDJ

Para targets que no son Serato, XfinAudio escribe archivos XML estándar en el formato esperado por cada plataforma:

- **Rekordbox**: XML `DJ_PLAYLISTS` 1.0.0 con metadata de tracks (Título, Artista, BPM, Key, Energía, Género).
- **Traktor**: NML v19 XML con entradas de colección y nodos de playlist.
- **VirtualDJ**: XML `VirtualFolder` con entradas `song` usando formato `artist - title`.

Estas exportaciones siguen la misma convención de agrupación por estrategia, timestamp y no destructiva que los crates Serato. El DJ selecciona el software objetivo desde un dropdown en la pantalla de export.

## Estado del proyecto

- **Autor y mantenedor:** [Freddy Molina](https://github.com/FmBlueSystem) — [BlueSystem.io](https://bluesystem.io), División de Audio.
- Licencia: open source bajo GPL-3.0-only. Ver `LICENSE` y `docs/open-source-license.md`.
- Modelo de distribución: XfinAudio se distribuye como paquete Python instalable (source/wheel); el resolver descarga mutagen, Pydantic y NumPy desde PyPI bajo sus propias licencias. El paquete no declara console script.
- **Bundle .app para macOS**: el candidato arm64 se ensambla con la receta del propietario en `packaging/macos/`, que exige el sello exacto del source, el manifest de FFmpeg y un gate verde del commit empaquetado. El spec de PyInstaller y su smoke script se eliminaron con Qt en 2.3.0. Los bundles no firmados sirven para uso personal; la distribución firmada/notarizada requiere Apple Developer ID y revisión legal separada.
- **Suite de tests**: ejecutar `uv run pytest -q` para ver el estado actual. Se aplica TDD estricto para cambios que modifican comportamiento.
- Plataforma objetivo: macOS, Python 3.12 o posterior. Las pruebas actuales de los flujos IA incluyen Linux/offscreen; no certifican interacción nativa macOS, instalación ni importación real en Serato.
- El QA manual histórico no certifica este candidato 2.3.1. Faltan pruebas separadas con credenciales/proveedor NaN reales y escucha musical; consulta CI para el commit exacto en revisión.
- Checklist de publicación: seguir `docs/repository-publication-checklist.md` antes de convertir un árbol local en repo público.

## Postura de seguridad y no-objetivos

XfinAudio tiene estos límites de escritura:

- No modifica archivos de audio fuera de la escritura de tags de loudness. El ajuste, activado por defecto, controla análisis y escritura: la sonoridad se guarda en su propia etiqueta y los campos de comentario y descripción nunca cambian; no hay interruptor separado de escritura.
- No renderiza, mezcla, time-stretchea, pitch-shiftea ni analiza waveforms.
- No hace BPM detection, beat tracking ni cue/phrase detection.
- Su único análisis de tonalidad es el control de tonalidad orientativo (essentia), que nunca reemplaza, corrige ni escribe la tonalidad de Mixed In Key: solo avisa y baja la confianza armónica (ver [`docs/key-doubt-warning.md`](docs/key-doubt-warning.md)). Ninguna otra detección de tonalidad entra en el alcance.
- No modifica live Serato database V2 files.
- Las demás escrituras se limitan a base, settings y archivos de export propios, además de exportaciones solicitadas explícitamente.
- Los Serato crate writes pasan únicamente por el explicit safe export/backup/validation flow documentado.

No-objetivos:

- Reemplazar Serato DJ Pro.
- Reemplazar Mixed In Key.
- Reemplazar el oído o experiencia del DJ.
- Auto-generar un set final sin revisión.
- Editar archivos de audio.
- Publicar un binario macOS firmado antes de completar signing, notarization, revisión de licencias y QA manual.

## Instalación

XfinAudio se distribuye como paquete Python, no como binario firmado. Se instala desde el repositorio en tu propio entorno:

```bash
uv add git+https://github.com/FmBlueSystem/XfinAudio.git
# o
pip install git+https://github.com/FmBlueSystem/XfinAudio.git
```

El paquete aporta el core Python y su servidor headless JSON-lines:

```bash
python -m xfinaudio.headless --data-dir /ruta/absoluta/a/datos
```

No declara console script, así que no existe un comando `xfinaudio`. La experiencia de escritorio es el shell Electron: sigue la [guía de desarrollo del escritorio](desktop-electron/README.md).

### Construir un bundle .app para macOS (opcional)

El candidato nativo arm64 se ensambla con la receta del propietario en `packaging/macos/`: requiere el sello exacto del source, el manifest de la closure de FFmpeg y un gate verde del commit empaquetado, por lo que no hay build local de un solo comando. Lee primero [packaging/macos/README.md](packaging/macos/README.md) y la [estrategia de empaquetado](docs/packaging-strategy.md). El spec de PyInstaller de la era Qt y su smoke script se eliminaron en 2.3.0.

#### Aplicaciones descargadas y estado de release

La verificación actual del código y los flujos IA no equivale a una nueva
`.app`/DMG firmada o notarizada. Si usas un binario existente, comprueba su origen,
versión y notas de release antes de abrirlo. Gatekeeper puede bloquear una app
sin firma; omitir ese aviso no demuestra seguridad ni compatibilidad. Consulta
la [estrategia de empaquetado](docs/packaging-strategy.md) y sus requisitos de
firma, notarización y QA manual.

PyPI no es el canal actual de distribución. Instala desde el repositorio o un
artefacto de release verificado y revisa las evidencias de esa revisión exacta.

## Inicio rápido para desarrollo

Requisitos: Python 3.12 y `uv`.

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

Lanzar el shell de escritorio local para QA manual:

```bash
uv venv --python 3.12 .venv-headless
uv pip sync --python .venv-headless/bin/python desktop-electron/requirements-headless.txt
cd desktop-electron
npm ci
XFIN_PYTHON="$(cd .. && pwd)/.venv-headless/bin/python" XFIN_DATA_DIR="$(mktemp -d -t xfinaudio-next.XXXXXX)" npm start
```

La [guía de desarrollo del escritorio](desktop-electron/README.md) documenta la receta, el directorio de datos aislado y la suite Node, que corre aparte de `pytest`.

## Compuertas de release

Antes de afirmar cualquier release, ejecutar gates automáticos y registrar gates manuales según `docs/release-readiness-smoke.md`:

```bash
uv run python scripts/release_gate_check.py --run
```

El runner ya incluye el smoke de release readiness, el type check, los chequeos de lint y formato y las compuertas de higiene de publicación; ejecutarlos otra vez por separado solo repite trabajo.

Manual desktop QA sigue siendo obligatorio para flujos reales de usuario. La redistribución como `.app`/DMG firmado para macOS requiere Apple Developer ID, notarization y revisión legal separada.

## Marcas registradas

XfinAudio es un proyecto independiente y no está afiliado, respaldado ni patrocinado por ninguna empresa de terceros cuyos productos o marcas se mencionan.

- **Mixed In Key** es una marca de Mixed In Key LLC.
- **Serato**, **Serato DJ Pro** y marcas relacionadas son marcas comerciales o marcas registradas de Serato Limited.
- **Camelot**, **Camelot Wheel** y **Camelot System** son marcas de Mixed In Key LLC.
- **Open Key Notation** es un estándar abierto.

Todas las demás marcas comerciales, nombres comerciales y logotipos mencionados son propiedad de sus respectivos dueños.

## Licencia y dependencias

El código fuente se distribuye bajo GPL-3.0-only. La redistribución debe cumplir GPLv3 y obligaciones de dependencias de terceros.

No legal advice or legal clearance is implied by this repository documentation. La redistribución binaria/app bundle requiere revisión legal para PySide6/Qt, mutagen y otras dependencias. Ver `NOTICE.md`, `docs/open-source-license.md` y `docs/third-party-license-inventory.md`.
