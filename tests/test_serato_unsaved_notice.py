"""MixExport P14: a Serato export of a list that is not saved in XfinAudio says so once, in its receipt."""

from __future__ import annotations

from pathlib import Path

from tests.test_headless_backend import tagged_flac
from xfinaudio.headless.backend import HeadlessBackend
from xfinaudio.headless.serato_export import UNSAVED_LIST_NOTICE


def _fixture(tmp_path: Path) -> tuple[HeadlessBackend, dict[str, object], str]:
    music = tmp_path / "music"
    for index in range(3):
        tagged_flac(music / f"{index}.flac", index)
    serato = tmp_path / "_Serato_"
    (serato / "Subcrates").mkdir(parents=True)
    backend = HeadlessBackend(tmp_path / "data")
    backend.execute("library.scan", {"root": str(music)})
    review = backend.execute("prep.generate", {"targetTrackCount": 2})
    destination = backend.execute("serato.registerDestination", {"seratoRoot": str(serato)})
    return backend, review, destination["destinationId"]


def _export(backend: HeadlessBackend, source: dict[str, object], destination_id: str, name: str) -> dict:
    preview = backend.execute("serato.preview", {"source": source, "destinationId": destination_id, "name": name})
    assert preview["canCommit"] is True
    return backend.execute("serato.commit", {"previewId": preview["previewId"], "confirmed": True})


def test_exporting_the_unsaved_review_names_it_in_the_receipt(tmp_path: Path) -> None:
    backend, review, destination_id = _fixture(tmp_path)

    receipt = _export(backend, {"kind": "review", "reviewId": review["reviewId"]}, destination_id, "Unsaved")

    assert UNSAVED_LIST_NOTICE == "Esta lista no está guardada en XfinAudio"
    assert receipt["notices"] == [UNSAVED_LIST_NOTICE]


def test_exporting_a_saved_set_has_no_unsaved_notice(tmp_path: Path) -> None:
    backend, review, destination_id = _fixture(tmp_path)
    saved = backend.execute("playlist.save", {"reviewId": review["reviewId"], "name": "22 nov"})

    receipt = _export(backend, {"kind": "saved", "playlistId": saved["id"]}, destination_id, "Saved")

    assert "notices" not in receipt
    assert receipt["validated"] is True
