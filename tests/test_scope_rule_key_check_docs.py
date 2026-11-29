"""Scope-rule docs: the single advisory key cross-check exception to «No DSP scope».

The user decision (2026-11-28, «Cambiar la regla: permitir un control de tono»):
Mixed In Key's key keeps ruling; essentia only warns when it looks doubtful. The
project rules state that one exception and keep every other DSP task out of scope.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
README = PROJECT_ROOT / "README.md"
CONTRIBUTING = PROJECT_ROOT / "CONTRIBUTING.md"
AGENTS = PROJECT_ROOT / "AGENTS.md"
DOCS = PROJECT_ROOT / "docs"

EXCEPTION_EN = "advisory key cross-check"
NEVER_REPLACES_EN = "never replaces, overrides, or writes the Mixed In Key key"
EXCEPTION_ES = "control de tonalidad orientativo"
NEVER_REPLACES_ES = "nunca reemplaza, corrige ni escribe la tonalidad de Mixed In Key"
LINK = "docs/key-doubt-warning.md"

# Claims that would widen the exception beyond a warning.
FORBIDDEN_CLAIMS = (
    "detects BPM",
    "BPM detection is supported",
    "beat tracking is supported",
    "replaces the Mixed In Key key with",
    "overrides the Mixed In Key key with",
    "writes the estimated key",
    "detecta el BPM",
    "reemplaza la tonalidad de Mixed In Key por",
)


def read(path: Path) -> str:
    """Read a repository text file with whitespace collapsed."""
    return " ".join(path.read_text(encoding="utf-8").split())


def section(path: Path, heading: str) -> str:
    """Return the body of a markdown section, up to the next heading of any level."""
    raw = path.read_text(encoding="utf-8")
    match = re.search(rf"^{re.escape(heading)}\n(.*?)(?=^#)", raw, flags=re.MULTILINE | re.DOTALL)
    assert match, f"Missing section {heading!r} in {path.name}"
    return " ".join(match.group(1).split())


def test_project_rules_state_the_single_key_cross_check_exception() -> None:
    for path in (AGENTS, CONTRIBUTING, README):
        text = read(path)
        assert EXCEPTION_EN in text, path.name
        assert NEVER_REPLACES_EN in text, path.name
        assert "only warns and lowers harmonic confidence" in text, path.name
        assert LINK in text, path.name


def test_project_rules_keep_bpm_detection_and_beat_tracking_out_of_scope() -> None:
    for path in (AGENTS, CONTRIBUTING, README):
        text = read(path)
        assert "BPM detection" in text, path.name
        assert "beat tracking" in text, path.name
        assert "cue/phrase detection" in text, path.name
        for claim in FORBIDDEN_CLAIMS:
            assert claim not in text, f"{path.name}: {claim!r}"


def test_agents_non_negotiable_and_checklist_carry_the_exception() -> None:
    raw = AGENTS.read_text(encoding="utf-8")
    row = next(line for line in raw.splitlines() if line.startswith("| No DSP scope |"))
    assert "No BPM/key detection" not in row
    assert "No BPM detection" in row
    assert EXCEPTION_EN in row
    assert NEVER_REPLACES_EN in row
    checklist = next(line for line in raw.splitlines() if "expand into DSP scope" in line)
    assert EXCEPTION_EN in checklist


def test_contributing_boundary_carries_the_exception() -> None:
    raw = CONTRIBUTING.read_text(encoding="utf-8")
    line = next(line for line in raw.splitlines() if line.startswith("- No DSP"))
    assert "key detection, BPM detection" not in line
    assert "BPM detection, beat tracking" in line
    assert EXCEPTION_EN in line


def test_readme_non_goals_in_both_languages_carry_the_exception() -> None:
    english = section(README, "## Safety posture and non-goals")
    assert "It does not perform key detection" not in english
    assert "It does not perform BPM detection, beat tracking, or cue/phrase detection" in english
    assert EXCEPTION_EN in english and NEVER_REPLACES_EN in english and LINK in english

    spanish = section(README, "## Postura de seguridad y no-objetivos")
    assert "No hace key detection" not in spanish
    assert "No hace BPM detection, beat tracking ni cue/phrase detection" in spanish
    assert EXCEPTION_ES in spanish and NEVER_REPLACES_ES in spanish and LINK in spanish


def test_readme_metadata_first_paragraphs_mention_the_exception() -> None:
    english = section(README, "### Metadata-first architecture")
    assert EXCEPTION_EN in english and LINK in english
    spanish = section(README, "### Arquitectura metadata-first")
    assert EXCEPTION_ES in spanish and LINK in spanish


def test_readme_no_longer_claims_blanket_no_key_analysis() -> None:
    text = read(README)
    for stale in (
        "It does not mix audio or detect BPM/key",
        "XfinAudio does not detect BPM or key from waveforms",
        "XfinAudio no detecta BPM ni key desde la forma de onda",
    ):
        assert stale not in text


def test_product_scope_docs_no_longer_list_key_detection_as_blanket_non_goal() -> None:
    smoke = read(DOCS / "release-readiness-smoke.md")
    assert "No key detection, BPM detection" not in smoke
    assert "No BPM detection, beat tracking" in smoke
    assert EXCEPTION_EN in smoke

    decision = read(DOCS / "xfinaudio-stack-and-scope-decision.md")
    assert "| Key detection | Prior research | OUT | Provided by Mixed In Key | Explicit non-goal |" not in decision
    assert EXCEPTION_EN in decision

    handoff = (DOCS / "IMPLEMENTATION_HANDOFF.md").read_text(encoding="utf-8")
    assert "- key detection;\n" not in handoff
    assert EXCEPTION_EN in " ".join(handoff.split())

    for path in (DOCS / "release-readiness-smoke.md", DOCS / "xfinaudio-stack-and-scope-decision.md"):
        text = read(path)
        for claim in FORBIDDEN_CLAIMS:
            assert claim not in text, f"{path.name}: {claim!r}"
