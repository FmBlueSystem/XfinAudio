# XfinAudio 2.44.0 Release Notes

Date: 2026-11-29

## Summary

2.44.0 is an **unreleased beta/source candidate** built on 2.43.0. It makes
replacing repeated tracks in «Revisar y exportar» shorter and clearer, a flow
found slow while testing a full set-preparation cycle:

- **Repeated rows are marked in the table** with a «Repetida» badge and their
  own «Reemplazar» action, so the DJ no longer picks the track from a long
  selector.
- **«Reemplazar» opens a panel with up to three candidates**, each with its
  facts, a listen button and a one-line description of the change.
- **«Resolver repetidos»** on the repeat warning replaces every repeat in one
  step, and «Deshacer» brings the repeats back.
- **A loading line shows** while candidates, a comparison or the resolution
  run, and the preview copy is now in Spanish.

No schema change: **no rescan and no profile run are needed** after updating.

## «Repetida» badge and «Reemplazar» on the row

Before this version, the «Pistas repetidas» warning named the repeats, but the
DJ had to find each one again in the «Ajustar una pista» selector to replace it.

What changed:

- Every row of a repeat group shows a **«Repetida»** badge. The rows are found
  with the same rules as the warning (the review payload lists them as
  `duplicateGroups`, with 1-based positions).
- Each marked row that the set controls do not protect has a
  **«Reemplazar»** action. The button stays disabled while a candidate request
  is pending.
- The «Reemplazar» button of the «Ajustar una pista» selector opens the same
  panel. «Subir», «Bajar», «Posición» and «Retirar y completar» work as before.

## Three candidates with facts, a listen button and the change

What changed:

- «Reemplazar» opens a compact panel with **up to three candidates**
  (`review.candidates`). Each shows **BPM · key · energy · duration**.
- Each candidate has a **listen button** that uses the preview player.
- Each candidate states the change it would make in one line, for example
  «Sale X → Entra Y · Transiciones 7→8: 0,95 → 0,90 · 8→9: 0,93 → 0,91 · se
  quita 1 repetido». Only the two transitions around the row change, so the
  line shows only those two, instead of two near-identical full reports.
- The ranking is the same as the single-replacement edit: the first candidate
  is what «Comparar reemplazo» offers. A candidate that would be another
  version of a track still in the list is never offered.
- **Opening the panel applies nothing.** «Usar» applies the chosen track as one
  undo step.

## «Resolver repetidos» with undo

What changed:

- The «Pistas repetidas» warning has a **«Resolver repetidos»** action
  (`review.resolve_duplicates`). It keeps the first member of each group, or
  its protected member, and replaces every other member with its best
  candidate, all as **one** edit.
- **«Deshacer» restores the list with its repeats** in one step.
- A member that is protected, or that no eligible track can replace, stays in
  the list and is reported. A list without repeats is refused with «Esta lista
  ya no tiene pistas repetidas.»
- The existing single «Comparar reemplazo» and replace commands keep their
  behaviour.

## Loading state and Spanish copy

- While candidates, a comparison or the resolution run, the review shows a
  loading line: «Buscando reemplazos…», «Comparando reemplazo local…»,
  «Aplicando el reemplazo elegido…» or «Reemplazando pistas repetidas…».
- The preview copy is Spanish. «Preview only; nothing has been applied.» is now
  «Solo es una vista previa; todavía no se ha aplicado nada.»

Details: [docs/duplicate-detection.md](duplicate-detection.md).

## How it was verified

- Python: **full suite 4062 passed**; `ruff check`, `ruff format --check` and
  `pyright` clean.
- Desktop: `npm test` in `desktop-electron` passes (1147 tests, 1133 passed,
  14 skipped locally).
- Focused tests: `tests/test_review_candidates.py`, the independent verifier
  probes in `tests/test_probe_t5_s3.py`, and the Electron tests
  `generated-review.test.mjs`, `generated-review-view.test.mjs`,
  `ipc-contract.test.mjs` and `renderer.review-prep-app.test.mjs`.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.44.0**.

## Known limitations

- **The same file listed twice is not resolved.** When one file appears at two
  positions, «Resolver repetidos» replaces neither copy and the list keeps
  both.
- «Resolver repetidos» picks the best candidate for each repeat; the DJ who
  wants to choose uses «Reemplazar» on each row instead.
- The 2.44.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
