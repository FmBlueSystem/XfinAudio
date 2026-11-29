"""S8: the public track carries its known release year so Crear lista can ask about its decade."""

from __future__ import annotations

from xfinaudio.headless.common import _public_track
from xfinaudio.library.models import TrackRecord


def test_public_track_publishes_a_known_release_year() -> None:
    assert _public_track(TrackRecord(path="/m/billie.mp3", release_year=1982))["year"] == 1982


def test_public_track_publishes_no_year_when_the_library_does_not_know_it() -> None:
    for year in (None, 0, -5):
        assert _public_track(TrackRecord(path="/m/untagged.mp3", release_year=year))["year"] is None
