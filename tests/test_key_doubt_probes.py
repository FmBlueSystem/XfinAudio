"""Verifier probes for the «Tonalidad dudosa» rule and scoring (S4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from xfinaudio.audio.key_estimate import KeyEstimate, KeyGuess, essentia_to_camelot, key_is_doubtful
from xfinaudio.library.models import TrackRecord
from xfinaudio.recommendation.scoring import KeyShiftConfig, TransitionScoringConfig, score_transition


def est(a: str, b: str) -> KeyEstimate:
    return KeyEstimate(edma=KeyGuess(camelot=a, strength=0.5), bgate=KeyGuess(camelot=b, strength=0.5))


def track(path: str, key: str | None, estimate: KeyEstimate | None = None) -> TrackRecord:
    return TrackRecord(
        path=path,
        title=path,
        bpm=124.0,
        camelot_key=key,
        energy_level=6,
        metadata_status="complete",
        key_estimate=estimate,
    )


@pytest.mark.parametrize(
    ("key", "estimate", "doubtful"),
    [
        ("8A", None, False),
        (None, est("9A", "9A"), False),
        ("  ", est("9A", "9A"), False),
        ("8A", est("8A", "9A"), False),
        ("8A", est("9A", "8A"), False),
        ("8a", est("8A", "3B"), False),
        (" 8A ", est("9A", "9A"), True),
        ("8A", est("9A", "10B"), True),
        ("8A", est("8B", "8B"), True),
    ],
)
def test_rule_boundaries(key: str | None, estimate: KeyEstimate | None, doubtful: bool) -> None:
    assert key_is_doubtful(key, estimate) is doubtful


@pytest.mark.parametrize(
    ("k", "s", "c"),
    [
        ("A", "minor", "8A"),
        ("C", "major", "8B"),
        ("F#", "minor", "11A"),
        ("Bb", "major", "6B"),
        ("Eb", "minor", "2A"),
        ("E", "major", "12B"),
    ],
)
def test_camelot_mapping_matches_research(k: str, s: str, c: str) -> None:
    assert essentia_to_camelot(k, s) == c


def test_factor_applies_once_when_both_tracks_are_doubtful() -> None:
    score = score_transition(track("/a", "8A", est("3B", "3B")), track("/b", "8A", est("4A", "5B")))
    assert score.component_scores["harmonic"] == pytest.approx(0.75)
    assert sum("Tonalidad dudosa" in w for w in score.warnings) == 2
    assert score.total_score > 0


def test_doubt_uses_stored_key_not_shifted_key() -> None:
    cfg = TransitionScoringConfig(key_shift=KeyShiftConfig(left_semitones=2))
    score = score_transition(track("/a", "8A", est("10A", "10A")), track("/b", "8A"), config=cfg)
    assert any("otro detector dice 10A" in w for w in score.warnings)


def test_v8_database_reopens_idempotently_with_one_backup(tmp_path: Path) -> None:
    import sqlite3

    from tests.test_key_estimate_storage import schema_v8_database
    from xfinaudio.library.track_repository import TrackRepository

    db = schema_v8_database(tmp_path)
    TrackRepository(db)
    before = db.read_bytes()
    TrackRepository(db)
    assert db.read_bytes() == before
    assert [p.name for p in tmp_path.glob("*.bak")] == ["tracks.db.schema-v8.bak"]
    with sqlite3.connect(tmp_path / "tracks.db.schema-v8.bak") as c:
        assert "key_estimate_json" not in {r[1] for r in c.execute("PRAGMA table_info(tracks)")}
