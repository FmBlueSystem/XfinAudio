# XfinAudio 2.45.0 Release Notes

Date: 2026-11-29

## Summary

2.45.0 is an **unreleased beta/source candidate** built on 2.44.0. It guides
«Crear lista» step by step and explains the review notices in plain Spanish,
following findings from testing a full set-preparation cycle:

- **The opening track's genre is shown**, and the form says whether the chosen
  preferred genre is compatible with it.
- **The form asks about the opening track's decade** instead of silently
  keeping an «Época» saved from a previous session.
- **The «Afinar selección» summary is labelled in Spanish**, and a list name
  remembered from the previous session can be cleared with «Borrar».
- **«Generar lista» shows its progress** with the elapsed seconds, and a failure
  offers «Reintentar».
- **The spectral-change notice is plain Spanish** with a colour legend; the raw
  codes stay under «más detalle».
- **The public track payload carries `year`.**

No schema change: **no rescan and no profile run are needed** after updating.

## Genre of the opening track

Before this version, the form showed the opening track's BPM and key but not its
genre, so the DJ could not tell whether the preferred genre suited it.

What changed:

- Under the chosen opening track the form shows «Género: Disco», or «Género: sin
  género en la biblioteca» when the library has none.
- Once a preferred genre is chosen it says «Compatible con la pista de apertura»
  or «Distinto al de la pista de apertura (Disco): la lista puede alejarse de su
  estilo».
- Compatibility is the genre catalog's own ranking, the same one that puts the
  compatible genres first in the picker. While that catalog is not loaded, the
  line only appears for the very same genre.

## The decade question

Before this version, an «Época» saved from a previous session stayed in place
silently, for example 1989–1999 with a 1982 opening track.

What changed:

- When the opening track has a release year, «Afinar selección» opens and asks
  «La pista de apertura es de 1982. ¿Usar su década (1980–1989)?» with «Usar
  1980–1989», «Mantener la época actual (1989–1999)» and «Sin límite». With no
  period set, only «Usar …» and «Sin límite» are offered.
- **The época never changes on its own**: it changes only through one of these
  buttons.
- The question is asked once per opening track. It is not shown when the year is
  unknown or the period already is that decade.
- The offered decade never runs past 2100: a 2100 track offers 2100–2100.

## Labelled summary and «Borrar» for a remembered name

What changed:

- The «Afinar selección» summary labels each part and uses the Spanish strategy
  names: «Estrategia: Hora punta · Género: Pop & Dance · Nombre: 90s», instead
  of «peak_time · Pop & Dance · 90s».
- A non-empty list name restored from the previous session shows «Nombre de la
  sesión anterior: 90s» with **«Borrar»**, which empties the field. The note goes
  away once the name is edited.

## Generation progress and «Reintentar»

Before this version, «Generar lista» showed only a small «…» on a disabled
button, sometimes for more than ten seconds.

What changed:

- While generating, a line under «Generar lista» shows a spinner, «Generando 3
  variantes…», the engine step it reports («Paso 2 de 3 · …») and the elapsed
  seconds.
- A failure shows «No se pudo generar la lista. <motivo>» with **«Reintentar»**,
  which sends the same form again, and the button is enabled again.

## Plain-Spanish spectral notice

Before this version, the review showed «Cambios espectrales: MIXED→GREEN (1
vez), …».

What changed:

- The notice now reads, for example, «El color del sonido cambia 4 veces en la
  lista: 1 vez de mezclado a verde y 3 veces de rojo a azul (mezclado: sin banda
  dominante, verde: medios, rojo: graves, azul: agudos).»
- The legend names only the colours that appear: rojo is graves, verde is
  medios, azul is agudos and mezclado is sin banda dominante. An unknown code
  shows as «otro color».
- The original codes stay available under **«más detalle»**.

## `year` in the public track payload

- Each public track sent by the headless core now has a **`year`** field with
  its known release year, or `null` when the library does not know it (a missing,
  zero or negative year). «Crear lista» uses it for the decade question.

Details: [docs/crear-lista-guidance.md](crear-lista-guidance.md).

## How it was verified

- Python: **full suite 4064 passed**; `ruff check`, `ruff format --check` and
  `pyright` clean.
- Desktop: `npm test` in `desktop-electron` passes (1171 tests, 1157 passed,
  14 skipped locally).
- Focused tests: `tests/test_public_track_year.py` and the Electron tests
  `prep-guidance.test.mjs`, `renderer.prep-guidance-app.test.mjs` and
  `review-notices.test.mjs`.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.45.0**.

## Known limitations

- Genre compatibility follows the genre catalog; it does not analyse the audio.
- The 2.45.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
