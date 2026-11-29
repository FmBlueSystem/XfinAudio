"""T14 verifier probe: the key-clash charge must never cost the DJ tracks.

A real, anonymised 25-track Rock 80s pool under the chill arc gave 20 tracks at
base and 1 track with the charge ("Arc subset beam search budget exhausted").
"""

from __future__ import annotations

import json
from pathlib import Path

from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.playlist_service import recommend_playlist

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "clash_charge_chill_pool.json").read_text())


def test_clash_charge_keeps_a_chill_arc_list_full_length() -> None:
    tracks = [TrackRecord.model_validate(track) for track in FIXTURE["tracks"]]
    result = recommend_playlist(
        tracks,
        FIXTURE["strategy"],
        controls=DJControls(start_path=FIXTURE["start"], manual_order_paths=[FIXTURE["start"]]),
        spectral_cohesion=FIXTURE["spectral_cohesion"],
        target_count=FIXTURE["target_count"],
        arc_strategy=FIXTURE["arc"],
    )
    assert len(result.ordered_tracks) == FIXTURE["target_count"], result.warnings
