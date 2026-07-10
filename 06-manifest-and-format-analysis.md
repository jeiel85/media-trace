# 06. Manifest and Format Analysis

## 1. Open-source reuse

- HLS syntax/model: `m3u8` Python package.
- DASH XML safety: `defusedxml` for untrusted XML controls.
- DASH traversal and namespace handling: `lxml` with network/entity access disabled.
- Media verification: FFprobe JSON.

MediaTrace adds policy, bounds, normalization and protected-media detection rather than writing complete protocol parsers from scratch.

## 2. HLS

The worker parses a fetched bounded text payload with `m3u8.loads`; network retrieval remains in the controlled HTTP layer. It maps master variants, media groups, subtitles, I-frame/image playlists, target duration, live/VOD/event status and segment duration summary.

Any key with method other than NONE, session key or unsupported encryption declaration produces a protected signal. Key URIs are redacted and never fetched.

## 3. DASH

DASH parsing supports static and dynamic MPDs, BaseURL inheritance, Period, AdaptationSet, Representation, SegmentTemplate, SegmentTimeline and SegmentList required for format explanation. The release does not implement a general DASH downloader; actual transfer is delegated to yt-dlp, Streamlink or FFmpeg.

Any `ContentProtection`, PSSH, default_KID, license URL or encrypted adaptation metadata produces a protected signal.

## 4. Compatibility

The planner maintains separate facts for:

- source container;
- video codec;
- audio codec;
- subtitle format;
- desired output container;
- remux compatibility;
- transcode requirement.

Release 1.0 proposes only copy/remux paths by default.

## 5. Estimated size

Use declared content length when trustworthy. Otherwise estimate from aggregate bandwidth × duration / 8, show the source fields and a confidence label. Live streams have no total estimate unless a recording duration is selected.

## v4.0 HLS/DASH and parser security corrections

HLS encryption state is tracked per segment. `EXT-X-KEY:METHOD=NONE` clears the active key and does not by itself block a stream. `AES-128`, `SAMPLE-AES`, any unknown non-`NONE` method and protected `EXT-X-SESSION-KEY` values are fail-closed protection signals; no key URI is fetched.

Before FFmpeg/FFprobe receives a manifest, Python parses it with byte/depth/item limits, validates every nested playlist, segment, subtitle, key and `BaseURL`, rejects private-network and unsafe schemes, and writes a host-owned local manifest where needed. XML parsing disables DTD, external entities, XInclude, XSLT, network access and huge-tree behavior.
