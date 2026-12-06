"""Packaging accepts exactly the gates the current release runner produces (S8)."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _runner_gate_names() -> list[str]:
    runner = _load("release_gate_check_for_packaging", ROOT / "scripts/release_gate_check.py")
    return [gate["name"] for gate in runner.build_listed_gates()]


def _sealed_root(tmp_path: Path) -> Path:
    """A minimal source root carrying the packaging code the macOS lane loads from it."""
    root = tmp_path / "source"
    for relative in ("packaging/linux/build.py", "scripts/release_gate_check.py"):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, root / relative)
    return root


def _linux() -> ModuleType:
    return _load("linux_package_under_test", ROOT / "packaging/linux/build.py")


def _macos(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(ROOT / "packaging/macos"))
    return _load("mac_package_under_test", ROOT / "packaging/macos/build.py")


def _report(root: Path, names: list[str]) -> dict:
    return {
        "mode": "run",
        "overall_status": "passed",
        "project_root": str(root),
        "source_sha256": _linux().source_digest(root),
        "gates": [{"name": name, "status": "passed", "return_code": 0} for name in names],
        "electron_tests": {"status": "passed", "passed": 3, "failed": 0, "skipped": 0},
    }


@pytest.fixture(params=["linux", "macos"])
def validate(request, monkeypatch):
    if request.param == "linux":
        return _linux().validate_gate
    return _macos(monkeypatch).validate_gate


def test_required_gates_equal_the_runner_gates():
    required = _linux().REQUIRED_GATES
    assert required == set(_runner_gate_names())
    assert "PyInstaller check-only" not in required


def test_report_with_exactly_the_runner_gates_is_accepted(tmp_path, validate):
    root = _sealed_root(tmp_path)
    validate(_report(root, _runner_gate_names()), root)


@pytest.mark.parametrize("missing", _runner_gate_names())
def test_report_missing_one_runner_gate_is_rejected(tmp_path, validate, missing):
    root = _sealed_root(tmp_path)
    report = _report(root, [name for name in _runner_gate_names() if name != missing])
    with pytest.raises(ValueError):
        validate(report, root)


def test_failed_gate_is_rejected(tmp_path, validate):
    root = _sealed_root(tmp_path)
    report = _report(root, _runner_gate_names())
    report["gates"][0]["status"] = "failed"
    with pytest.raises(ValueError):
        validate(report, root)


def test_non_zero_return_code_is_rejected(tmp_path, validate):
    root = _sealed_root(tmp_path)
    report = _report(root, _runner_gate_names())
    report["gates"][-1]["return_code"] = 1
    with pytest.raises(ValueError):
        validate(report, root)


def test_mismatched_source_seal_is_rejected(tmp_path, validate):
    root = _sealed_root(tmp_path)
    report = _report(root, _runner_gate_names())
    report["source_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        validate(report, root)


def test_check_only_mode_is_rejected(tmp_path, validate):
    root = _sealed_root(tmp_path)
    report = _report(root, _runner_gate_names())
    report["mode"] = "check-only"
    with pytest.raises(ValueError):
        validate(report, root)
