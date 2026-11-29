# Crear lista guidance and review copy

Date: 2026-11-29. Source: the full-cycle test plan, specs S7–S11 (tasks T6 and T7).

## Crear lista

- **Genre of the opening track (S7).** Under the chosen opening track the form shows
  «Género: Disco» (or «Género: sin género en la biblioteca»). Once a preferred genre is
  chosen it says «Compatible con la pista de apertura» or «Distinto al de la pista de apertura
  (Disco): la lista puede alejarse de su estilo». Compatibility is the genre catalog's own
  ranking (`headless/genres.py` `build_catalog`): a catalog seeded with the opening track lists
  its genre and the genres that mix with it in the `compatible` group; every other genre is
  distinct. While that catalog is not loaded the line only appears for the very same genre.
- **Decade of the opening track (S8).** When the opening track has a release year (the public
  track now carries `year`, `null` when unknown), «Afinar selección» opens and asks
  «La pista de apertura es de 1982. ¿Usar su década (1980–1989)?» with «Usar 1980–1989»,
  «Mantener la época actual (1989–1999)» and «Sin límite». With no period set only «Usar …» and
  «Sin límite» are offered. The question is not shown when the year is unknown or the period
  already is that decade, and it is asked once per opening track. The period changes only
  through one of these buttons, never on its own.
- **Summary and remembered name (S9).** The «Afinar selección» summary labels each part and
  shows Spanish strategy names: «Estrategia: Hora punta · Género: Pop & Dance · Nombre: 90s».
  A non-empty name restored from the previous session shows «Nombre de la sesión anterior: 90s»
  with «Borrar», which empties the field. The note goes away once the name is edited.
- **Generate feedback (S10).** While generating, a line under «Generar lista» shows a spinner,
  «Generando 3 variantes…», the engine step it reports («Paso 2 de 3 · …») and the elapsed
  seconds. A failure shows «No se pudo generar la lista. <motivo>» with «Reintentar», which
  sends the same form again; the button is enabled again.

## Review

- **Spectral changes (S11).** The core summary «Cambios espectrales: MIXED→GREEN (1 vez), …»
  (`playlist_service.py` `_spectral_jump_warnings`) is shown as «El color del sonido cambia
  4 veces en la lista: 1 vez de mezclado a verde y 3 veces de rojo a azul.» Colours: RED rojo,
  GREEN verde, BLUE azul, MIXED mezclado. The raw codes stay under «más detalle».
