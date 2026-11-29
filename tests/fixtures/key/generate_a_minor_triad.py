"""Write the synthetic A-minor fixture used by the key-estimate tests.

Usage (from the repository root):
    .venv/bin/python -I tests/fixtures/key/generate_a_minor_triad.py tests/fixtures/key/a_minor_triad_3s.wav

A2 bass plus the A3-C4-E4 triad, three harmonics each (halving amplitude), 3 s,
44.1 kHz mono 16-bit PCM. A minor is Camelot 8A. Pure numpy and the standard
``wave`` module, so the bytes do not depend on an audio library.
"""

from __future__ import annotations

import sys
import wave

import numpy as np

SAMPLE_RATE = 44100
SECONDS = 3.0
FREQUENCIES = (110.0, 220.0, 261.6256, 329.6276)


def main(target: str) -> None:
    t = np.arange(int(SAMPLE_RATE * SECONDS)) / SAMPLE_RATE
    signal = sum(
        sum((0.5**harmonic) * np.sin(2 * np.pi * frequency * (harmonic + 1) * t) for harmonic in range(3))
        for frequency in FREQUENCIES
    )
    signal = 0.3 * signal / np.max(np.abs(signal))
    with wave.open(target, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes((signal * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    main(sys.argv[1])
