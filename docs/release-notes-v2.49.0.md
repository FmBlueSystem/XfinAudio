# XfinAudio 2.49.0 Release Notes

Date: 2026-11-29

## Summary

2.49.0 is an **unreleased beta/source candidate** built on 2.48.0. It gives the
desktop app a new look, so opening it shows at once that it changed:

- **A new palette, «Noche violeta»**: an electric violet accent on deep
  blue-black surfaces replaces the old teal/cyan look.
- **Every colour now comes from one set of design tokens** in
  `desktop-electron/renderer/styles.css`.
- **Text and controls meet WCAG AA contrast**, and a test keeps it that way.
- **Nothing else changes**: layout, sizes, spacing, copy and behaviour are the
  same as in 2.48.0.

No schema change: **no rescan and no profile run are needed** after updating.

## «Noche violeta»

- **Accent**: electric violet (`#9b8cff`), a lighter violet on hover, and a
  dark ink (`#16112e`) for the text on violet buttons. The active navigation
  item, primary buttons, focus rings, progress, sliders and the brand mark use
  it.
- **Surfaces**: deep blue-black, from the app background (`#0d0e16`) through
  the sidebar (`#12131d`) and cards (`#171926`) to raised elements
  (`#1e2030`), with borders around `#2a2d40`.
- **Every former teal tint** (selected rows, key pills, status lines, the
  selected variant, the playing row) now uses a violet or neutral equivalent.
- **Semantic colours stay apart from the accent**, so they still read at a
  glance:
  - **amber** for warnings and doubtful keys (`#e7c27a`, unchanged);
  - **rose** for errors and clashes;
  - **green** for OK and ready (`#6fd39b`).
- **The BlueSystem brand blue** (`#3b8cff`) is kept.

## Design tokens

All colours are CSS custom properties declared once in `:root`:

- background and surfaces (`--bg`, `--bg-sidebar`, `--surface`,
  `--surface-raised`, `--surface-hover`, `--surface-sunken`);
- borders (`--border`, `--border-strong`, `--border-control`);
- text (`--text`, `--text-secondary`, `--text-muted`, `--text-disabled`);
- accent (`--accent`, `--accent-hover`, `--accent-soft`, `--accent-on` and a
  few tints);
- warning, danger and success, each with a soft background and a border;
- the overlay and the shadows.

Outside `:root`, `styles.css` holds no hex, `rgb()` or `rgba()` literal, so a
future palette change is a change to `:root` alone. The renderer scripts and
`index.html` draw no colours of their own.

## Contrast guarantee

The new test `desktop-electron/tests/palette-contrast.test.mjs` reads the
`:root` tokens and checks:

- **4.5:1** for primary, secondary and muted text on every surface, input
  placeholders, primary button labels (normal and hovered), the active
  navigation item, accent text, and the warning, error and ready colours on
  their own backgrounds;
- **3:1** for UI components: the focus ring and primary button edge against
  the background, and input and button edges against their fields;
- that no colour literal appears outside `:root`, that every `var()` names a
  declared token, that the accent stays violet and apart from amber, rose and
  green, and that focus rings stay 2px in the accent colour.

## How it was verified

- Python: **full suite 4228 passed**; `ruff check` and `ruff format --check`
  clean; `uv lock --check` clean.
- Desktop: `npm test` in `desktop-electron` passes (1193 tests, 1179 passed,
  14 skipped locally).
- The new contrast test was written first and failed on the 2.48.0 stylesheet
  (no tokens, colour literals outside `:root`, a cyan accent).
- Tests that pinned an old colour value now pin the token instead:
  `brand.test.mjs` (brand blue), `key-doubt.test.mjs` (amber) and
  `serato-export-view.test.mjs` (disabled field).
- A headless render of the built renderer was checked by eye.
- Release metadata: `tests/test_electron_candidate_metadata.py` and the public
  docs tests pass; `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.49.0**.

## Known limitations

- Only the colours changed; there is no light theme and no theme switch.
- Disabled controls use a dimmer text colour on purpose; WCAG exempts inactive
  controls from the contrast minimum.
- The 2.49.0 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
