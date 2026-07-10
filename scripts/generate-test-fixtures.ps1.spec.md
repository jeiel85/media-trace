# Test Fixture Generation Script Specification

Implement `scripts/generate-test-fixtures.ps1` during GOAL 13.

## Inputs

- `-FfmpegPath`
- `-FfprobePath`
- `-OutputDirectory`
- optional `-Force`

## Outputs

- `sample-360p.mp4`: 8 seconds, H.264 + AAC.
- `sample-720p.mp4`: 8 seconds, H.264 + AAC.
- `audio-en.m4a`: 8 seconds AAC tone.
- `audio-ko.m4a`: 8 seconds AAC alternate tone.
- HLS master with 360p/720p variants and two audio groups.
- WebVTT subtitle fixture.
- DASH static MPD with separate audio/video representations.

## Requirements

- Deterministic duration and metadata.
- No copyrighted source media; use generated color/test patterns and sine tones.
- Verify each output with FFprobe.
- Fail on any non-zero tool exit.
- Write `fixtures-manifest.json` with SHA-256 and media metadata.
- Do not generate any real encrypted content; protected tests use manifest markers only.
