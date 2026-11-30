"""The 3 % generation gate gives variable-tempo tracks the scorer's 2-point allowance (S3, L9).

Rule: a pair is playable when ``bpm_gate_difference_percent`` (the BPM difference
minus ``VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT`` when either track has
``tempo_variable``) is within the 3 % ceiling. Fixed-tempo pairs use no allowance.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.fixtures import fixed_tempo_library
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.controls import DJControls
from xfinaudio.recommendation.optimizer import recommend_sequence
from xfinaudio.recommendation.playlist_service import recommend_playlist
from xfinaudio.recommendation.scoring import (
    VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT,
    bpm_difference_percent,
    bpm_gate_difference_percent,
)

# T14 re-pinned two lists, both traced under an arc, when a key clash began to
# cost the optimizer more than one arc slot: «build|/lib/03.flac|10|build»
# (mean 0.591 -> 0.705, clashes 2 -> 1) and «harmonic_journey|None|None|None»
# (mean 0.782 -> 0.792, clashes 1 -> 1). The BPM band alone leaves both unchanged,
# checked with anchor_bpm_band=False.
GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "fixed_tempo_golden.json").read_text())


def track(path: str, bpm: float, *, variable: bool = False, key: str = "8A") -> TrackRecord:
    return TrackRecord(
        path=path,
        title=path.strip("/"),
        bpm=bpm,
        camelot_key=key,
        energy_level=5,
        genre="Disco",
        tags=["Disco"],
        metadata_status="complete",
        tempo_variable=variable,
        tempo_marker_count=3 if variable else 1,
    )


def test_gate_difference_uses_the_scoring_allowance() -> None:
    fixed = (track("/a", 100.0), track("/b", 104.0))
    variable = (track("/a", 100.0), track("/b", 104.0, variable=True))

    assert VARIABLE_TEMPO_BPM_ALLOWANCE_PERCENT == 2.0
    assert bpm_gate_difference_percent(*fixed) == bpm_difference_percent(100.0, 104.0) == 4.0
    assert bpm_gate_difference_percent(*variable) == 2.0
    assert bpm_gate_difference_percent(variable[1], variable[0]) == 2.0


def test_generated_list_places_a_variable_track_four_percent_away() -> None:
    tracks = [track("/start", 100.0), track("/live", 104.0, variable=True)]

    result = recommend_playlist(tracks, "harmonic_journey", controls=DJControls(start_path="/start"))

    assert [item.path for item in result.ordered_tracks] == ["/start", "/live"]
    assert not any("superó el 3.0%" in warning for warning in result.warnings)
    assert any(text.startswith("Tempo variable") for text in result.transition_scores[0].warnings)


def test_same_pair_with_fixed_tempo_is_still_rejected() -> None:
    tracks = [track("/start", 100.0), track("/live", 104.0)]

    result = recommend_playlist(tracks, "harmonic_journey", controls=DJControls(start_path="/start"))

    assert [item.path for item in result.ordered_tracks] == ["/start"]
    assert "Se descartaron 1 pista(s) generada(s) porque el salto entre BPM vecinos superó el 3.0%" in result.warnings


def test_arc_subset_reaches_a_variable_track_through_the_neighbour_lookup() -> None:
    tracks = [track("/start", 100.0), track("/live", 104.0, variable=True), track("/far", 104.0)]

    result = recommend_sequence(
        tracks, start_path="/start", arc_strategy="warmup", arc_length=2, max_bpm_difference_percent=3.0
    )

    assert [item.path for item in result.ordered_tracks] == ["/start", "/live"]


def test_arc_subset_still_cannot_reach_a_fixed_track_four_percent_away() -> None:
    tracks = [track("/start", 100.0), track("/far", 104.0)]

    result = recommend_sequence(
        tracks, start_path="/start", arc_strategy="warmup", arc_length=2, max_bpm_difference_percent=3.0
    )

    assert [item.path for item in result.ordered_tracks] != ["/start", "/far"]


def test_variable_allowance_is_bounded_by_the_gate() -> None:
    tracks = [track("/start", 100.0), track("/live", 106.0, variable=True)]

    result = recommend_playlist(tracks, "harmonic_journey", controls=DJControls(start_path="/start"))

    assert [item.path for item in result.ordered_tracks] == ["/start"]


def test_fixed_tempo_generated_lists_match_base() -> None:
    assert fixed_tempo_library.generated_lists() == GOLDEN["lists"]


def test_fixed_tempo_neighbour_sets_match_base() -> None:
    assert fixed_tempo_library.neighbour_sets() == GOLDEN["neighbours"]
