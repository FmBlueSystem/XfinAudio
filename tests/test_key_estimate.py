"""essentia key estimate and the «Tonalidad dudosa» rule (S4).

Rule: a stored Mixed In Key key is doubtful when it equals neither the ``edma``
nor the ``bgate`` estimate. A track with no estimate, or with no stored key, is
never doubtful.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from xfinaudio.audio.analyzer import EssentiaKeyAnalyzer
from xfinaudio.audio.key_estimate import (
    CURRENT_KEY_ESTIMATE_VERSION,
    KeyEstimate,
    KeyGuess,
    analyze_key_estimate,
    essentia_to_camelot,
    key_doubt_alternatives,
    key_is_doubtful,
)

FIXTURE = Path(__file__).parent / "fixtures" / "key" / "a_minor_triad_3s.wav"
FIXTURE_SHA256 = "3a0e7671c856183d79a3ab408edc283b1098afc35174f1fa5a8168f67aadedda"


def estimate(edma: str, bgate: str) -> KeyEstimate:
    return KeyEstimate(edma=KeyGuess(camelot=edma, strength=0.8), bgate=KeyGuess(camelot=bgate, strength=0.7))


def test_fixture_is_the_documented_tone() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256


def test_analyzer_estimates_a_minor_with_both_profiles_and_leaves_the_file_untouched() -> None:
    before = FIXTURE.read_bytes()

    result = EssentiaKeyAnalyzer().analyze(FIXTURE)

    assert result is not None
    assert result.edma.camelot == "8A"
    assert result.bgate.camelot == "8A"
    assert 0.5 < result.edma.strength <= 1.0
    assert 0.5 < result.bgate.strength <= 1.0
    assert result.analyzer == "essentia 2.1-beta6-dev KeyExtractor"
    assert result.analysis_version == CURRENT_KEY_ESTIMATE_VERSION
    assert FIXTURE.read_bytes() == before


def test_unreadable_audio_has_no_estimate(tmp_path: Path) -> None:
    broken = tmp_path / "broken.flac"
    broken.write_bytes(b"not audio")

    assert analyze_key_estimate(broken) is None
    assert analyze_key_estimate(tmp_path / "missing.flac") is None


@pytest.mark.parametrize(
    ("key", "scale", "camelot"),
    [
        ("A", "minor", "8A"),
        ("C", "major", "8B"),
        ("Ab", "minor", "1A"),
        ("G#", "minor", "1A"),
        ("B", "major", "1B"),
        ("F#", "major", "2B"),
        ("Eb", "minor", "2A"),
        ("E", "major", "12B"),
        ("C#", "minor", "12A"),
    ],
)
def test_essentia_names_map_to_camelot_like_the_research(key: str, scale: str, camelot: str) -> None:
    assert essentia_to_camelot(key, scale) == camelot


@pytest.mark.parametrize(
    ("stored", "edma", "bgate", "doubtful"),
    [
        ("8A", "8A", "8A", False),  # exact with both
        ("8A", "8A", "9A", False),  # exact with edma only
        ("8A", "3B", "8A", False),  # exact with bgate only
        ("8a", "8A", "8A", False),  # stored keys compare case-insensitively
        ("8A", "8B", "8B", True),  # relative: still not equal to either
        ("8A", "9A", "9A", True),  # fifth
        ("8A", "3B", "11A", True),  # other
    ],
)
def test_doubtful_when_the_stored_key_equals_neither_estimate(
    stored: str, edma: str, bgate: str, doubtful: bool
) -> None:
    assert key_is_doubtful(stored, estimate(edma, bgate)) is doubtful


def test_unanalysed_or_keyless_tracks_are_never_doubtful() -> None:
    assert key_is_doubtful("8A", None) is False
    assert key_is_doubtful(None, estimate("9A", "9A")) is False
    assert key_doubt_alternatives("8A", None) == ()


def test_alternatives_name_edma_first_and_bgate_only_when_it_differs() -> None:
    assert key_doubt_alternatives("8A", estimate("9A", "9A")) == ("9A",)
    assert key_doubt_alternatives("8A", estimate("9A", "10B")) == ("9A", "10B")
    assert key_doubt_alternatives("8A", estimate("8A", "10B")) == ()
