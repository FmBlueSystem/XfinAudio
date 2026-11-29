# Key-estimate fixtures

Synthetic audio for the essentia key-estimate stage (`audio/key_estimate.py`).
No real music is committed.

| File | Content | Expected key | SHA-256 |
|------|---------|--------------|---------|
| `a_minor_triad_3s.wav` | A2 bass + A3-C4-E4 triad, three harmonics each, 3 s, 44.1 kHz mono 16-bit PCM | A minor = Camelot **8A** with both `edma` and `bgate` | `3a0e7671c856183d79a3ab408edc283b1098afc35174f1fa5a8168f67aadedda` |

Regenerate (from the repository root):

```bash
.venv/bin/python -I tests/fixtures/key/generate_a_minor_triad.py tests/fixtures/key/a_minor_triad_3s.wav
shasum -a 256 tests/fixtures/key/a_minor_triad_3s.wav
```

Observed with essentia 2.1b6.dev1389 (`2.1-beta6-dev`) on macOS arm64:
`edma` → A minor, strength 0.905; `bgate` → A minor, strength 0.823.
