"""T14 verifier probe: the key-clash charge must never cost the DJ tracks.

A real, anonymised 25-track Rock 80s pool under the chill arc gave 20 tracks at
base and 1 track with the charge ("Arc subset beam search budget exhausted").
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation import optimizer, playlist_service
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.playlist_service import PlaylistRecommendation, recommend_playlist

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


def _chill(**sizing) -> PlaylistRecommendation:
    tracks = [TrackRecord.model_validate(track) for track in FIXTURE["tracks"]]
    return recommend_playlist(
        tracks,
        FIXTURE["strategy"],
        controls=DJControls(start_path=FIXTURE["start"], manual_order_paths=[FIXTURE["start"]]),
        spectral_cohesion=FIXTURE["spectral_cohesion"],
        arc_strategy=FIXTURE["arc"],
        **sizing,
    )


def _known_seconds(result: PlaylistRecommendation, segment: float) -> float:
    return sum(min(track.duration or 0.0, segment) for track in result.ordered_tracks)


def test_clash_charge_never_costs_a_minute_sized_list_known_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    # Forty minutes of two-minute segments: the charged search exhausted its beam
    # here too and left the opening alone in the slot.
    slot = {"target_duration_minutes": 40, "played_seconds_per_track": 120}
    charged = _chill(**slot)
    monkeypatch.setattr(optimizer, "key_clash_penalty", lambda _arc_weight: 0.0)
    uncharged = _chill(**slot)

    assert len(charged.ordered_tracks) >= len(uncharged.ordered_tracks), charged.warnings
    assert _known_seconds(charged, 120) >= _known_seconds(uncharged, 120), charged.warnings


def test_a_list_the_charge_fills_keeps_its_single_charged_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    # Fifteen tracks fit without exhausting the beam: the uncharged search never runs.
    charged: list[bool] = []
    real_sequence = playlist_service.recommend_sequence

    def spying_sequence(*args, **kwargs):
        charged.append(kwargs.get("key_clash_charge", True))
        return real_sequence(*args, **kwargs)

    monkeypatch.setattr(playlist_service, "recommend_sequence", spying_sequence)
    result = _chill(target_count=15)

    assert len(result.ordered_tracks) == 15
    assert charged and all(charged), charged


@pytest.mark.parametrize("minutes", [20, 30, 40])
def test_charge_never_plays_below_slot_or_uncharged(monkeypatch: pytest.MonkeyPatch, minutes: int) -> None:
    # The verifier's probe: a charged list plays at least the slot, or at least
    # what the uncharged search plays when that one also falls short.
    slot = {"target_duration_minutes": minutes, "played_seconds_per_track": 120}
    charged = _chill(**slot)
    monkeypatch.setattr(optimizer, "key_clash_penalty", lambda _arc_weight: 0.0)
    uncharged = _chill(**slot)

    assert _known_seconds(charged, 120) >= min(_known_seconds(uncharged, 120), minutes * 60), charged.warnings
