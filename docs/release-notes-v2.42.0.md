# XfinAudio 2.42.0 Release Notes

Date: 2026-11-28

## Summary

2.42.0 is an **unreleased beta/source candidate** built on 2.41.0. It brings
three small, separate changes chosen from the 2026-11-28 research, each one
asked for by the DJ in their own words:

- **«Dejar de pisar el comentario»** — writing loudness **never overwrites the
  comment or description fields again**, in any format. Loudness goes only into
  its own tag.
- **«BPM de tempo variable aparte»** — tracks whose Serato beatgrid has more
  than one tempo marker and whose grid segments differ by more than 2 % in
  tempo are flagged **«BPM variable»**, are no longer treated as
  having one exact BPM, and a read-only command, `bpm_review`, lists the
  half/double and 2/3 BPM disagreements for review.
- **«Aviso de tonalidad dudosa»** — a second key detector, **essentia**, runs in
  the background and the app marks the key with a short **«8A ⚠ 9A?»**, and the
  tooltip **«Tonalidad dudosa: otro detector dice 9A»**, when the Mixed In Key
  key disagrees with it. Mixed In Key still decides the key.

Two of them add database columns (schema **v7 → v9**), so **after updating, the
library needs one rescan and one profile run** before the new flags and warnings
appear. See [After updating](#after-updating-rescan-and-profile-run).

## Loudness never overwrites comments

Before this version, writing loudness also wrote the FLAC `COMMENT` and
`DESCRIPTION` tags (and the matching comment fields in the other formats), so
any text the DJ kept there was replaced.

What changed:

- Loudness is written **only to its own tag** in every format: FLAC
  `XFINAUDIO_LOUDNESS`, ID3 `TXXX:XFINAUDIO_LOUDNESS`, and the MP4 freeform atom
  `----:com.bluesystemio.xfinaudio:XFINAUDIO_LOUDNESS`.
- **`DESCRIPTION` is not written either**, because Serato shows it as the
  comment column. FLAC `COMMENT`/`DESCRIPTION`, ID3 `COMM` and MP4 `©cmt`/`desc`
  are left byte-for-byte as they were.
- Files written by **older versions still read**: loudness stored in the old
  comment field is still recognised.
- **Comments already overwritten stay as they are.** This version does not
  restore or rewrite them; it only stops doing it from now on.
- The analysis confirmation dialog, the **Sonoridad** page, `AGENTS.md`,
  `CONTRIBUTING.md`, `SECURITY.md` and the README now say that comments are never
  changed.

The loudness setting still gates both the analysis and the automatic tag write;
there is no separate tag-write switch.

## Variable-tempo BPM: «BPM variable» and `bpm_review`

A track is **tempo variable** when its Serato beatgrid (`SERATO_BEATGRID`, read
read-only) has **more than one marker** **and** the tempos of its segments
spread **more than 2 %** (`(max − min) / median`, segment BPM =
`60 · beats / (next position − position)`). Serato also adds markers for small
drifts: on the author's library the marker count alone flagged 8 182 of the
10 370 gridded tracks (79 %), most of them agreeing with Mixed In Key within
0.5 %. With the 2 % spread rule 3 828 are flagged (36.9 %): 24.3 % of the tracks
where Mixed In Key and Serato agree within 0.5 %, and 95.3 % of those more than
2 % apart. The measurement table is in
[docs/bpm-variable-and-review.md](bpm-variable-and-review.md).

What changed:

- The scan stores, per track, `tempo_variable`, `tempo_marker_count` and
  `serato_bpm` (schema **v8**). The grid blob itself is not stored.
- **«BPM variable»** is shown next to the BPM in the library table, the list
  editor and the opening-track picker. The backend sends it as the additive
  field `bpmVariable` on every public track.
- In recommendation, a pair where **either track is tempo variable** gets a
  shared **2-point BPM allowance** and the warning **«Tempo variable…»**, instead
  of being rejected. The same helper feeds the BPM score and every 3 % generation
  gate, so a variable pair may sit up to 5 % apart; 6 % is still rejected.
- **Fixed-tempo pairs behave exactly as before**: scores, generated lists and
  neighbour sets are pinned against the previous commit.
- A **read-only review list**:

  ```bash
  python -m xfinaudio.headless.bpm_review --data-dir "<XfinAudio data folder>" --output revisar-bpm.csv
  ```

  It lists tracks where Mixed In Key's BPM and Serato's grid BPM disagree as
  **`doble/mitad`** or **`2/3 o 3/2`**, so the DJ can listen to them. It opens the
  database with SQLite `mode=ro` and writes **no tag** into any music file; the
  only write is the `--output` file. `--output` is optional (without it the list
  goes to the screen); the file must not exist yet, and the library's own
  database files are refused, so the command never replaces a file.

Details and limits: [docs/bpm-variable-and-review.md](bpm-variable-and-review.md).

## The doubtful-key warning («Tonalidad dudosa»)

A new, fourth stage of **«Completar / reintentar perfiles»** estimates every
track's key with essentia `KeyExtractor`, twice on the same decode (profiles
`edma` and `bgate`), and stores the estimate per track (schema **v9**).

- **Rule:** a key is **«dudosa»** when the stored Mixed In Key key equals
  **neither** the `edma` nor the `bgate` estimate. A track without an estimate or
  without a stored key is never doubtful.
- **UI:** wherever a library track's key is shown, a doubtful key carries a
  short amber mark on the same line, **«8A ⚠ 9A?»**, or «⚠ 9A/10B?» when the two
  profiles differ, so the row keeps its height. The full Spanish sentence,
  **«Tonalidad dudosa: otro detector dice 9A»** or «…otros detectores dicen 9A
  y 10B», is the hover tooltip and what a screen reader reads.
- **Recommendation:** for a pair with a doubtful key, the harmonic component
  counts at **0.75**, once per pair, with a warning such as «la compatibilidad
  armónica cuenta al 75%». The pair is never rejected, and pairs with no doubtful
  key score exactly as before (pinned against the previous commit).
- **Mixed In Key stays authoritative.** The estimate never replaces, overrides
  or writes the stored key, in the library, in exports or in any music file.
- **Background, one track at a time:** the stage runs on the profile job's own
  thread, commits each result as it finishes, and can be cancelled. Measured cost
  is about **1 s per track** (about 3 h for a 10 000-track library on one core).
- **Without essentia** only the key stage is skipped: spectral, danceability and
  edges run as before, `profiles.status` sends the additive field
  `keyAvailable: false`, and the summary says «Tonalidad (segundo detector): no
  disponible (falta essentia); no bloquea los perfiles.»

Details and the reasoning behind the rule and the 0.75 factor:
[docs/key-doubt-warning.md](key-doubt-warning.md).

## The «No DSP scope» rule has one narrow exception

XfinAudio still does **no BPM detection, beat tracking, waveform analysis,
cue/phrase detection, rendering, mixing, time-stretching or pitch-shifting**.
After the DJ's decision **«Cambiar la regla: permitir un control de tono»**, the
rule now names **one** exception: the **advisory key cross-check** above, which
only warns and lowers harmonic confidence and never replaces or writes the
Mixed In Key key. No other key detection is in scope.

`AGENTS.md`, `CONTRIBUTING.md`, the README and the scope docs state the
exception, and `tests/test_scope_rule_key_check_docs.py` still rejects BPM
detection, beat tracking and key-replacement claims.

## After updating: rescan and profile run

Both schema migrations are **additive** (`ALTER TABLE … ADD COLUMN`, only when
missing) and idempotent, and each writes the usual pre-migration copy first
(`tracks.db.schema-v7.bak`, then `tracks.db.schema-v8.bak`) and restores it if
the migration fails. No existing value is changed or deleted. But the new
columns start empty:

- The spread rule adds no column. A library already scanned with the
  marker-count rule keeps those flags until it is **rescanned once**.
- Until the library is **rescanned once**, every track reads as fixed tempo,
  no «BPM variable» is shown, and `bpm_review` reports that there is no Serato
  BPM yet.
- Until a **profile run** («Completar / reintentar perfiles») has estimated the
  keys, no «Tonalidad dudosa» warning appears and the key stage shows its tracks
  as pending.

## Packaging notes

- **essentia is a new runtime dependency**, held to a bounded range that admits
  only 2.1b6.dev1389 (`essentia>=2.1b6.dev1389,<2.1b6.dev1390`), because it is
  the only release with a CPython 3.12 macOS arm64 wheel. It is a dev
  pre-release and the range cannot float: the next build, `2.1b6.dev1438`, ships
  cp314 wheels only, and a looser bound such as `<2.2` would let `uv lock
  --upgrade` pick it. It brings in `pyyaml` and `six`.
- **Where essentia is installed.** The release ships wheels only (no sdist), for
  CPython 3.12 and 3.13 on macOS (x86_64, arm64) and Linux x86_64. An environment
  marker in `pyproject.toml` installs it only there
  (`python_version < '3.14' and (sys_platform == 'darwin' or (sys_platform == 'linux' and platform_machine == 'x86_64'))`).
  On Python 3.14, Windows or Linux aarch64 XfinAudio still installs without it, and
  only the key stage is skipped (`keyAvailable: false`).
- **Where installation fails.** The marker cannot express the C library or the
  macOS version. On **musl Linux x86_64** (for example Alpine), on **Apple
  silicon below macOS 15** and on **Intel Macs below macOS 13** the marker still
  selects essentia, but no compatible wheel exists (`manylinux_2_17_x86_64`,
  `macosx_15_0_arm64`, `macosx_13_0_x86_64`) and there is no sdist, so
  installation fails there. The key stage is not skipped on those hosts.
- **The macOS floor rises to macOS 15 on Apple silicon.** The arm64 wheel is
  built with `minos 15.0`, and the app declares no `LSMinimumSystemVersion` of its
  own. There is **no Linux aarch64 wheel**.
- The wheel **vendors its own native libraries** (about 46 MB in
  `essentia/.dylibs/`), including an **FFmpeg 2.8-era libav**, **libx264** and
  **FFTW**, each under its own terms and separate from the app's own FFmpeg. They
  need their own review before any binary redistribution.
- essentia is **AGPL-3.0-only**; the compatibility note with GPL-3.0-only
  XfinAudio is recorded in `NOTICE.md` and
  [docs/third-party-license-inventory.md](third-party-license-inventory.md). That
  is a recorded note, not legal clearance.
- The PyInstaller recipe adds `--collect-all essentia`, pinned by
  `tests/test_freeze_collects_essentia.py`. **No frozen bundle was built** for
  this version, so the bundle's actual contents have not been inspected.

## How it was verified

- Python: **full suite 3927 passed**; `ruff` and `pyright` clean.
- Renderer: **1115 pass / 0 fail** locally.
- Each of the three changes was checked by an independent verifier on its own
  commit: comments byte-for-byte unchanged in every format; the v7 → v8 and
  v8 → v9 migrations backed up, idempotent and restored on failure; fixed-tempo
  and no-doubt results identical to the previous commit; no path writes the
  estimated key. A read-only smoke run on 7 **copied** FLAC files matched the
  research estimates on 7 of 7, at about 0.76 s per track.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.42.0**.

## Known limitations

- «BPM variable» is decided only from Serato's grid. Mixed In Key's `BEATGRID`
  gives no marker count, and MP3/AIFF grids are not read, so those files never
  show the flag.
- The DJ readiness «Continuidad de BPM» check still reports the raw jump, so a
  4 % variable-tempo pair shows as «needs review» (export is still allowed).
- A «Tonalidad dudosa» is a disagreement between programs, not proof of an
  error; nobody knows which one is right. The candidate-pool ordering does not
  yet take the doubt into account.
- The 2.42.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
