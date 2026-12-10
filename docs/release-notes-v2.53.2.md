# XfinAudio 2.53.2 Release Notes

Date: 2026-12-10

## Summary

2.53.2 is an **unreleased beta/source candidate** built on 2.53.1. It adds one
packaging fix:

- **The macOS package audit accepts the Essentia libraries again.** The native
  audit in `packaging/macos/build.py` no longer rejects the frozen core with
  «Runtime rpath escapes bundle» for the Essentia libraries that PyInstaller
  links into `_internal/`.

No app behavior change and no schema change: **no rescan and no profile run
are needed** after updating.

## How the audit resolves `@loader_path`

- PyInstaller places each Essentia library as `_internal/<lib>.dylib`, a symlink
  to `_internal/essentia/.dylibs/<lib>.dylib`, whose rpath is `@loader_path/../..`.
- dyld expands `@loader_path` from the real (symlink-resolved) location of the
  loading image, so that rpath points to `_internal/`, inside the bundle. The
  audit expanded it from the symlink's own folder instead, landing outside the
  bundle, and failed on 15 libraries.
- `audit_binary` in `packaging/macos/dependencies.py` now expands `@loader_path`
  from the image's real path for both rpaths and dependencies, as dyld does.
- The bundle checks stay: an rpath that escapes from the real location is still
  rejected with «Runtime rpath escapes bundle», and a symlink whose target is
  outside the bundle is still rejected.

## How it was verified

- New tests in `tests/test_macos_dependencies.py`: a symlinked Essentia-style
  library with `@loader_path/../..` is accepted by `audit_binary` and
  `audit_tree`; an rpath escaping from the real location is rejected, also when
  reached through a symlink whose own folder would keep it inside; a symlink
  pointing outside the bundle is rejected.
- Release metadata: `tests/test_electron_candidate_metadata.py` passes;
  `pyproject.toml`, `uv.lock`, `desktop-electron/package.json`,
  `desktop-electron/package-lock.json` and this file agree on **2.53.2**.

## Known limitations

- The change affects only local macOS packaging validation; the running app is
  the same as 2.53.1.
- The 2.53.2 candidate is source-only: no installer, updater or binary
  redistribution is claimed by this version.
