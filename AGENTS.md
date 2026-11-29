# XfinAudio Agent Governance — gentle-ai SDD/TDD

> This `AGENTS.md` governs this repository root and its subdirectories.
> It takes precedence over the global `AGENTS.md` for this project.

## Project identity

**XfinAudio** is a GPL-3.0-only, metadata-driven DJ playlist assistant for macOS.
Maintainer: **Freddy Molina** — [BlueSystem.io](https://bluesystem.io) Audio Division.

## Methodology

This repository follows **gentle-ai SDD/TDD**:

- **SDD** (Spec-Driven Development): every non-trivial change produces durable artifacts under `openspec/`.
- **TDD** (Test-Driven Development): every behavior-changing task follows RED → GREEN → REFACTOR → VERIFY.
- **gentle-ai**: changes are executed incrementally through explicit phase gates, not as monolithic patches.

When working on behavior changes, features, refactors, or bug fixes, use the project skill:

- **Skill**: `gentle-ai-sdd-tdd` — `.atl/skills/gentle-ai-sdd-tdd/SKILL.md`

## Non-negotiables

| Rule | Why |
|------|-----|
| Strict TDD | Write or update the failing test before production code. |
| No audio mutation | Metadata scanning remains read-only. Loudness is the only audio-write exception. The loudness setting is enabled by default and gates both analysis and automatic tag writing; it writes loudness only into its own tag and never changes comment or description fields. There is no separate tag-write switch. |
| No DSP scope | No BPM detection, waveform analysis, beat tracking, cue/phrase detection, rendering, mixing, time-stretching, pitch-shifting. One narrow exception: the advisory key cross-check (essentia), which never replaces, overrides, or writes the Mixed In Key key; it only warns and lowers harmonic confidence (see `docs/key-doubt-warning.md`). No other key detection. |
| No live Serato DB V2 writes | Crate exports stay behind the safe export/backup/validation flow. |
| 400-line review budget | Exceeding it requires an explicit chained-PR plan. |
| Immutable `AppState` | Use `state.model_copy(update=...)`; never mutate in place. |
| Pinned dependencies | Use `>=lower,<upper` in `pyproject.toml` and update `uv.lock`. |

## SDD artifact locations

- `openspec/config.yaml` — project SDD configuration.
- `openspec/changes/<change-name>/` — active and historical changes.
- `openspec/specs/<capability>/spec.md` — durable capability specifications.

Every active change must contain:

```text
proposal.md
spec.md
design.md
tasks.md
apply-progress.md
verify-report.md
state.yaml   # schema: gentle-ai.sdd-state.v1
```

## Verification before finishing

Run this and ensure it passes:

```bash
uv run python scripts/release_gate_check.py --run
```

The gate already includes the test suite with coverage, the type check, and the lint and format
checks, so running them separately only repeats work.

The coverage floor lives in `pyproject.toml` (`[tool.coverage.report] fail_under`) and nowhere
else. Never pass `--cov-fail-under` on a command line: the flag overrides the config, so the
number a maintainer edits in `pyproject.toml` would stop being the number that gates.

For focused work, run the smallest relevant `pytest` target first, then the full suite.

## Cutting a release

A release is cut only from a green state, and the gate result must belong to the
exact commit being tagged:

- The `Non-audio release gates` workflow on `main` must be green for the commit
  the tag will point at. A red run on `main` blocks any tag, bump, or DMG build
  until it is fixed — cutting a release over a red run is how v2.0.0 shipped a
  candidate that failed its own type-check (see
  `docs/reviews/2026-09-v2-gate-remediation/README.md`).
- Locally built DMGs are release artifacts too: build them only after
  `release_gate_check.py --run` passed on the exact packaged commit.
- The publish workflow (manual-only since 2026-09-29; PyPI is not a release
  channel for this project) re-runs the gates before any publish. That guard
  exists; it is the last line of defense, not the process.

## Agent checklist

- [ ] I understand the change as a gentle-ai SDD/TDD change.
- [ ] I created or updated the required `openspec/` artifacts.
- [ ] I wrote or updated a failing test before production code (strict TDD).
- [ ] I kept the change within the 400-line review budget or planned chained PRs.
- [ ] I did not mutate audio files outside documented loudness tag writing or expand into DSP scope beyond the advisory key cross-check.
- [ ] I did not write to live Serato database V2 files.
- [ ] I ran the verification commands and they pass.
- [ ] I did not create project-root `build/` or `dist/` artifacts.
- [ ] I respected `AppState` immutability and existing architecture boundaries.

## Related documents

- `.atl/skills/gentle-ai-sdd-tdd/SKILL.md` — detailed skill instructions.
- `CONTRIBUTING.md` — human contributor guide.
- `openspec/config.yaml` — SDD configuration.
