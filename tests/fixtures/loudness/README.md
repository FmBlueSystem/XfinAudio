# Synthetic loudness fixtures

`synthetic_tone_1khz.wav` is the committed 3-second source tone (SHA-256
`1cc3c200533b04ab502187521fe83c52e80632c0842e46ade33af899157f0430`). The
M4A fixtures are generated from it with the commands below, using the recorded
FFmpeg 8.0.1 fixture encoder (`ffmpeg -version` SHA-256
`7353334517ad3b7d889b9e7f5ff69c6ade10848dce703c2a66cd937f94c737e6`):

```bash
ffmpeg -y -hide_banner -loglevel error -i synthetic_tone_1khz.wav -c:a aac -profile:a aac_low -movflags +faststart synthetic_tone_1khz_aac.m4a
ffmpeg -y -hide_banner -loglevel error -i synthetic_tone_1khz.wav -c:a alac -movflags +faststart synthetic_tone_1khz_alac.m4a
```

- AAC-LC: `synthetic_tone_1khz_aac.m4a`, SHA-256 `3fd9dc58cdc6246c862ceb6499e8cb6a032c129802662e8f8af1cb65693c0cdb`
- ALAC: `synthetic_tone_1khz_alac.m4a`, SHA-256 `a4c3272c66e9d174200433a3355b6745dfa65984d596c0ac8ad0a8b08d79ad1f`

`synthetic_tone_1khz.flac` (SHA-256
`bade7a68a29053f767e55d135b5ff3fdb4191a782146782a23b749d3c65308b0`) is the same tone
encoded losslessly with no metadata, used by the FLAC tag write-back tests (always on a
temp copy):

```bash
ffmpeg -y -hide_banner -loglevel error -i synthetic_tone_1khz.wav -c:a flac -map_metadata -1 -fflags +bitexact synthetic_tone_1khz.flac
```

The ID3 tag write-back tests (always on temp copies) also use 1-second MP3 and AIFF
cuts of the same tone, with no metadata (the WAV tests copy `synthetic_tone_1khz.wav`):

```bash
ffmpeg -y -hide_banner -loglevel error -i synthetic_tone_1khz.wav -t 1 -c:a libmp3lame -b:a 64k -map_metadata -1 -fflags +bitexact -write_id3v1 0 synthetic_tone_1khz_1s.mp3
ffmpeg -y -hide_banner -loglevel error -i synthetic_tone_1khz.wav -t 1 -c:a pcm_s16be -map_metadata -1 -fflags +bitexact synthetic_tone_1khz_1s.aiff
```

- MP3: `synthetic_tone_1khz_1s.mp3`, SHA-256 `5800ab9e3b14269d6aca7de18c326559c6622113e5df3019936d36c9c985e5b9`
- AIFF: `synthetic_tone_1khz_1s.aiff`, SHA-256 `8833aeb730852df1cfdb106fcb4d784b64a2b44630a2585e4fba13c9a0eefa3a`

Both M4A containers report exactly 3.000000 seconds. The frozen-path test prefers
`XFINAUDIO_FFMPEG_BINARY` for the rebuilt bundle candidate and otherwise uses a
compatible developer FFmpeg; it performs real decoding and never fakes metrics.
