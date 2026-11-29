"""The essentia dependency, its licence and the «Tonalidad dudosa» rule are documented (S4, S5)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_notice_records_essentia_version_licence_and_gpl_compatibility() -> None:
    notice = read("NOTICE.md")

    assert "essentia 2.1b6.dev1389" in notice
    assert "AGPL-3.0-only" in notice
    assert "GPLv3 §13" in notice


def test_inventory_records_the_wheel_and_its_packaging_impact() -> None:
    inventory = read("docs/third-party-license-inventory.md")

    assert "| `essentia` | 2.1b6.dev1389 | AGPL-3.0-only |" in inventory
    assert "macosx_15_0_arm64" in inventory
    assert "--collect-all essentia" in inventory


def test_key_doubt_doc_states_the_rule_the_factor_and_the_warning() -> None:
    doc = read("docs/key-doubt-warning.md")

    assert "equals neither the `edma` nor the `bgate` estimate" in doc
    assert "never doubtful" in doc
    assert "`KEY_DOUBT_HARMONIC_FACTOR` = 0.75" in doc
    assert "«Tonalidad dudosa: otro detector dice 9A»" in doc
    assert "76.4 %" in doc
    assert "schema v9" in doc


def test_readme_explains_the_warning_in_both_languages() -> None:
    readme = read("README.md")

    assert "### Doubtful keys («Tonalidad dudosa»)" in readme
    assert "### Tonalidad dudosa" in readme
    assert readme.count("docs/key-doubt-warning.md") >= 2
