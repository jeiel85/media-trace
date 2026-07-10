# 13. Packaging and Toolchain

## Pinned baselines

| Tool | Baseline |
|---|---|
| .NET SDK | 10.0.301 |
| CPython | 3.13.14 |
| yt-dlp | 2026.6.9 |
| Streamlink | 8.4.0 |
| Playwright Python | 1.61.0 |
| m3u8 | 6.0.0 |
| selectolax | 0.4.10, Windows wheel gate required |
| lxml | 6.1.1 |
| truststore | 0.10.4+ locked by uv |
| PyInstaller | 6.21.0 |
| WPF packages | `Directory.Packages.props` |
| Python packages | `python/pyproject.toml`, then committed `uv.lock` |

Versions not explicitly pinned in `pyproject.toml` are constrained by a reviewed range and become exact through `uv.lock`.

## Release layout

```text
MediaTrace/
├─ MediaTrace.exe
├─ worker/MediaTrace.Worker.exe + _internal/
├─ browsers/chromium-<revision>/
├─ tools/ffmpeg/<version>/ffmpeg.exe, ffprobe.exe
├─ licenses/
├─ THIRD_PARTY_NOTICES.txt
└─ manifests/
```

## Build order

1. validate design/contracts;
2. locked NuGet restore/build/test;
3. wheel-only `uv sync --frozen --all-groups --no-install-project`, with only explicitly reviewed extras such as `youtube-ejs`;
4. Python format/lint/type/test/audit;
5. install matching Playwright Chromium into staging;
6. build PyInstaller onedir worker from `python/MediaTrace.Worker.spec` and run framed smoke test;
7. hash worker, browser and external tools;
8. build WPF package/installer;
9. run packaged smoke tests on clean Windows VM;
10. generate merged SBOM, notices and release report.

## External tools

FFmpeg distribution selection is not inferred from filename. Record source, configuration and actual license implications. Deno/EJS is absent from private v1.

## Updates

No unreviewed in-app auto-update in release 1.0. The Settings page may report that a newer maintenance package exists only after a future signed update design is approved.


## Private-v1 build tool lock

PowerShell 7.4+ and uv 0.10.0 are mandatory. `uv.exe` is downloaded from the approved source, SHA-256 verified and staged read-only. `python/uv.lock` is committed; normal build scripts never update it.
