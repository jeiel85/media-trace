# 27. Python Worker Architecture

## Mission

The worker concentrates the fast-changing web and media ecosystem in Python so MediaTrace can directly reuse mature projects and update adapters without destabilizing WPF state, persistence or security.

## Package layout

```text
mediatrace_worker/
├─ __main__.py
├─ bootstrap.py
├─ protocol/       # framing, messages, dispatch, cancellation
├─ core/           # limits, capabilities, operation registry
├─ analyzers/      # yt-dlp, Streamlink, static, browser, HLS, DASH
├─ downloads/      # HTTPX, yt-dlp, Streamlink, FFmpeg
├─ plugins/        # first-party adapter registry hooks and allowlist
├─ security/       # redaction and safe serialization
└─ tooling/        # child process and external tool probes
```

## Worker invariants

- stdout is protocol-only;
- stderr is structured redacted diagnostics;
- no SQLite access;
- no UI;
- no system/user Python config import;
- no dynamic package install;
- no `eval`, `exec`, shell command strings or arbitrary module paths;
- every operation is registered, bounded and cancellable;
- every external object is mapped to MediaTrace Pydantic models before return.

## Async model

The main loop uses `asyncio`. Each RPC operation runs in an `asyncio.TaskGroup` with child cancellation. Blocking library calls are executed through `asyncio.to_thread` only behind a semaphore. Browser and network operations use native async APIs.

## Capability model

Capabilities are factual and granular:

```text
extract.yt_dlp
extract.streamlink
analyze.static_html
analyze.hls
analyze.dash
browser.chromium
browser.persistent_profile
download.httpx
download.yt_dlp
download.streamlink
media.ffmpeg
media.ffprobe
js.deno
```

The host enables features only after handshake and health checks.

## Crash policy

No in-process recovery is attempted after framing corruption, unhandled loop exception, package inventory mismatch or repeated plugin fatal errors. The worker exits with a typed code; the host records a redacted crash summary and starts a fresh worker when policy permits.
