"""A small library whose best transitions run through tolerant repeats (T11).

Every song sits on the same tempo, key and energy as the opening track, so the
optimizer would gladly chain both versions of one song. The filler tracks are a
tempo step and a key step away, so they only enter the list when a repeat may not.
"""

from __future__ import annotations

from pathlib import Path

from xfinaudio.headless.backend import HeadlessBackend
from xfinaudio.headless.common import _public_track
from xfinaudio.library.models import TrackRecord

OPENING = "Billie Jean"
TELL_ME_WHY = "Tell Me Why"
TELL_ME_WHY_ULTIMIX = "Tell Me Why Tell me why (Ultimix)"
GHOSTBUSTERS = "Ghostbusters"
GHOSTBUSTERS_TYPO = "Ghostbusters (kwikMIX by DJ X)"
POINT_OF_NO_RETURN = "Point Of No Return"
COME_GO_WITH_ME = "Come Go With Me"
FILLERS = ("Filler One", "Filler Two", "Filler Three")

# (title, artist, bpm, key): the repeats are perfect neighbours, the fillers are not.
_TRACKS = (
    (OPENING, "Michael Jackson", 120.0, "8A"),
    (TELL_ME_WHY, "Exposé", 120.0, "8A"),
    (TELL_ME_WHY_ULTIMIX, "Exposé", 120.2, "8A"),
    (GHOSTBUSTERS, "Ray Parker Jr.", 120.1, "8A"),
    (GHOSTBUSTERS_TYPO, "Ray Partker Jr.", 120.3, "8A"),
    (POINT_OF_NO_RETURN, "Exposé", 120.4, "8A"),
    (COME_GO_WITH_ME, "Exposé", 120.5, "8A"),
    (FILLERS[0], "Filler Act One", 123.0, "9A"),
    (FILLERS[1], "Filler Act Two", 117.0, "7A"),
    (FILLERS[2], "Filler Act Three", 123.5, "9B"),
)
# The distinct songs: the opening, one of each repeated pair, two more Exposé songs, the fillers.
DISTINCT_SONGS = 8


def repeat_library(tmp_path: Path) -> tuple[HeadlessBackend, dict[str, TrackRecord]]:
    """A backend over the ten tracks above, keyed by title."""
    root = tmp_path / "music"
    root.mkdir()
    records = [
        TrackRecord(
            path=str(root / f"{index:03}.flac"),
            title=title,
            artist=artist,
            bpm=bpm,
            camelot_key=key,
            energy_level=7,
            duration=200.0 + 10 * index,
            genre="Pop & Dance",
            release_year=1984,
            metadata_status="complete",
        )
        for index, (title, artist, bpm, key) in enumerate(_TRACKS)
    ]
    for record in records:
        Path(record.path).touch()
    backend = HeadlessBackend(tmp_path / "data")
    backend.roots = [root]
    backend.repository.save_scan_results(records)
    return backend, {record.title or "": record for record in records}


def track_id(record: TrackRecord) -> str:
    return _public_track(record)["id"]
