"""essentia installs only where its pinned release ships a wheel (PR #409 review).

``essentia==2.1b6.dev1389`` publishes no sdist and only cp312/cp313 wheels for
macOS (x86_64, arm64) and Linux x86_64. Without an environment marker, any other
interpreter or platform cannot install XfinAudio at all, so the per-stage
fallback (key stage reports ``keyAvailable: false``) would never run there.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]


def _essentia() -> Requirement:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    found = [Requirement(item) for item in project["dependencies"] if item.startswith("essentia")]
    assert len(found) == 1
    return found[0]


def _env(python: str, platform: str, machine: str) -> dict[str, str]:
    return {
        "python_version": python,
        "python_full_version": f"{python}.0",
        "sys_platform": platform,
        "platform_machine": machine,
        "implementation_name": "cpython",
        "platform_python_implementation": "CPython",
    }


def test_essentia_stays_pinned_exactly() -> None:
    assert str(_essentia().specifier) == "==2.1b6.dev1389"


@pytest.mark.parametrize(
    ("python", "platform", "machine", "installed"),
    [
        ("3.12", "darwin", "arm64", True),
        ("3.12", "darwin", "x86_64", True),
        ("3.12", "linux", "x86_64", True),
        ("3.13", "darwin", "arm64", True),
        ("3.13", "linux", "x86_64", True),
        ("3.14", "darwin", "arm64", False),
        ("3.14", "linux", "x86_64", False),
        ("3.12", "linux", "aarch64", False),
        ("3.12", "win32", "AMD64", False),
    ],
)
def test_essentia_marker_matches_the_published_wheels(
    python: str, platform: str, machine: str, installed: bool
) -> None:
    marker = _essentia().marker
    assert marker is not None, "essentia needs an environment marker"
    assert marker.evaluate(_env(python, platform, machine)) is installed
