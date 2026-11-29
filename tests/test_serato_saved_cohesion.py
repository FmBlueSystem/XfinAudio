"""T2/S4: a saved-set export preview binds the spectral cohesion its readiness was assessed with."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_headless_backend import tagged_flac
from xfinaudio.headless.backend import HeadlessBackend
from xfinaudio.headless.common import BackendError

STALE_COHESION = "La cohesión espectral cambió desde la vista previa; vuelve a previsualizar la exportación"


def _saved_fixture(tmp_path: Path) -> tuple[HeadlessBackend, dict[str, object], str, Path]:
    music = tmp_path / "music"
    for index in range(3):
        tagged_flac(music / f"{index}.flac", index)
    serato = tmp_path / "_Serato_"
    subcrates = serato / "Subcrates"
    subcrates.mkdir(parents=True)
    backend = HeadlessBackend(tmp_path / "data")
    backend.execute("library.scan", {"root": str(music)})
    review = backend.execute("prep.generate", {"targetTrackCount": 2})
    saved = backend.execute("playlist.save", {"reviewId": review["reviewId"], "name": "22 nov"})
    destination = backend.execute("serato.registerDestination", {"seratoRoot": str(serato)})
    return backend, {"kind": "saved", "playlistId": saved["id"]}, destination["destinationId"], subcrates


def _set_cohesion(backend: HeadlessBackend, value: float) -> None:
    current = backend.execute("profiles.settings.get", {})
    backend.execute("profiles.settings.update", {"revision": current["revision"], "spectralCohesion": value})


def _tree(root: Path) -> list[str]:
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def test_a_cohesion_change_after_the_preview_rejects_the_confirmation(tmp_path: Path) -> None:
    backend, source, destination_id, subcrates = _saved_fixture(tmp_path)
    before = backend.execute("profiles.settings.get", {})["spectralCohesion"]
    preview = backend.execute("serato.preview", {"source": source, "destinationId": destination_id})
    assert preview["canCommit"] is True
    serato_before = _tree(subcrates.parent)

    _set_cohesion(backend, 0.9 if before != 0.9 else 0.1)
    for method, params in (
        ("serato.confirmation", {"previewId": preview["previewId"]}),
        ("serato.commit", {"previewId": preview["previewId"], "confirmed": True}),
    ):
        with pytest.raises(BackendError) as failure:
            backend.execute(method, params)
        assert (failure.value.code, str(failure.value)) == ("stale_source", STALE_COHESION)

    assert _tree(subcrates.parent) == serato_before
    assert list(subcrates.iterdir()) == []


def test_an_unchanged_cohesion_still_confirms_the_saved_set(tmp_path: Path) -> None:
    backend, source, destination_id, subcrates = _saved_fixture(tmp_path)
    preview = backend.execute("serato.preview", {"source": source, "destinationId": destination_id})

    receipt = backend.execute("serato.commit", {"previewId": preview["previewId"], "confirmed": True})

    assert receipt
    assert any(path.suffix == ".crate" for path in subcrates.iterdir())
