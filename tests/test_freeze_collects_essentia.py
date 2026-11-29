"""The frozen core must carry essentia's native module, submodules and vendored dylibs (S4).

``audio/key_estimate.py`` imports essentia lazily, so PyInstaller's import scan
never sees it; the freezer collects it explicitly, as it already does for librosa.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _build_module():
    spec = importlib.util.spec_from_file_location("essentia_freeze_build", ROOT / "packaging/linux/build.py")
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


@pytest.mark.parametrize(("locked", "collected"), [("essentia==2.1b6.dev1389\n", True), ("soundfile==0.14.0\n", False)])
def test_freeze_collects_essentia_only_when_it_is_locked(tmp_path: Path, monkeypatch, locked: str, collected: bool):
    build = _build_module()
    monkeypatch.setattr(build, "python_notices", list)
    lock = tmp_path / "desktop-electron/requirements-headless.txt"
    lock.parent.mkdir()
    lock.write_text(locked)

    command = build.freeze_command(tmp_path, tmp_path / "output", tmp_path / "ffmpeg")

    pairs = list(zip(command, command[1:], strict=False))
    assert (("--collect-all", "essentia") in pairs) is collected
