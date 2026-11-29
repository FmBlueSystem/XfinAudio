"""A doubtful key lowers harmonic confidence instead of rejecting the pair (S4).

Rule: when either track's stored key is doubtful (``key_is_doubtful``), the
harmonic component is multiplied by ``KEY_DOUBT_HARMONIC_FACTOR`` (0.75) and a
«Tonalidad dudosa» warning names the other detector's key. Pairs with no
doubtful key score exactly as they did at ``a2d50db``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fixtures.key_doubt_library import library, pair_scores
from xfinaudio.audio.key_estimate import KeyEstimate, KeyGuess
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.scoring import KEY_DOUBT_HARMONIC_FACTOR, TransitionScoringConfig, score_transition

GOLDEN = Path(__file__).parent / "fixtures" / "key_doubt_golden.json"


def estimate(edma: str, bgate: str) -> KeyEstimate:
    return KeyEstimate(edma=KeyGuess(camelot=edma, strength=0.8), bgate=KeyGuess(camelot=bgate, strength=0.7))


def track(path: str, key: str, guess: KeyEstimate | None = None) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=path,
        bpm=124.0,
        camelot_key=key,
        energy_level=6,
        genre="House",
        tags=["House"],
        metadata_status="complete",
        key_estimate=guess,
    )


def test_the_factor_is_three_quarters() -> None:
    assert KEY_DOUBT_HARMONIC_FACTOR == 0.75


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_doubtful_key_reduces_harmonic_credit_and_warns(side: str) -> None:
    plain_left, plain_right = track("/a.flac", "8A"), track("/b.flac", "9A")
    doubtful = estimate("3B", "3B")
    left = plain_left.model_copy(update={"key_estimate": doubtful}) if side == "left" else plain_left
    right = plain_right.model_copy(update={"key_estimate": doubtful}) if side == "right" else plain_right
    config = TransitionScoringConfig()

    before = score_transition(plain_left, plain_right, config=config)
    after = score_transition(left, right, config=config)

    assert after.component_scores["harmonic"] == pytest.approx(before.component_scores["harmonic"] * 0.75)
    assert 0.0 < after.total_score < before.total_score, "kept, not rejected"
    label = "pista izquierda" if side == "left" else "pista derecha"
    assert f"Tonalidad dudosa en la {label}: otro detector dice 3B" in " ".join(after.warnings)
    assert {k: v for k, v in after.component_scores.items() if k != "harmonic"} == {
        k: v for k, v in before.component_scores.items() if k != "harmonic"
    }


def test_both_doubtful_tracks_are_named_and_the_factor_applies_once() -> None:
    left = track("/a.flac", "8A", estimate("9A", "10B"))
    right = track("/b.flac", "8A", estimate("8B", "8B"))

    result = score_transition(left, right, config=TransitionScoringConfig())

    assert result.component_scores["harmonic"] == pytest.approx(0.75)
    joined = " ".join(result.warnings)
    assert "Tonalidad dudosa en la pista izquierda: otros detectores dicen 9A y 10B" in joined
    assert "Tonalidad dudosa en la pista derecha: otro detector dice 8B" in joined


def test_agreeing_or_missing_estimates_do_not_change_the_score() -> None:
    plain = score_transition(track("/a.flac", "8A"), track("/b.flac", "9A"))
    agreeing = score_transition(
        track("/a.flac", "8A", estimate("8A", "1B")), track("/b.flac", "9A", estimate("4B", "9A"))
    )

    assert agreeing == plain


def test_no_doubt_pairs_score_exactly_as_at_a2d50db() -> None:
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert expected["base"] == "a2d50db"

    assert pair_scores() == expected["pairs"]
    # Estimates that agree with the stored key leave every pair exactly as before, too.
    agreeing = [item.model_copy(update={"key_estimate": estimate(item.camelot_key or "", "1A")}) for item in library()]
    assert pair_scores(agreeing) == expected["pairs"]
