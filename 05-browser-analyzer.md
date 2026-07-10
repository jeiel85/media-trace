# 05. Browser Analyzer — Playwright Python

## 1. Runtime

Use Playwright Python 1.61.0 with its matching Chromium revision. Browser binaries are application-local and integrity-checked. The release does not use Selenium, WebView2 automation, stealth packages or CAPTCHA solvers.

## 2. Persistent profiles

A profile is stored under the MediaTrace application data directory and identified by an opaque profile ID. The worker receives only the approved profile path. The host owns creation/deletion policy and treats the directory as sensitive.

## 3. Evidence collection

Observe:

- request/response URL, method, resource type and safe headers;
- response content type and bounded body sample for manifest/API candidates;
- page/frame navigation;
- popup creation;
- browser download events;
- `video`/`audio` element currentSrc, source list, duration and readyState;
- MediaSource/blob evidence;
- EME methods and media `encrypted` events;
- WebSocket URLs only as redacted metadata; payload capture is off by default.

## 4. Instrumentation

Use `add_init_script` only for MediaTrace-owned passive observation hooks. Hooks may report media element changes and protected-media signals, but may not alter site behavior, spoof browser properties or bypass checks.

## 5. Interactive flow

1. Host requests browser session.
2. Worker launches headed persistent Chromium.
3. User logs in or starts playback.
4. User selects “playback started; rescan”.
5. Worker observes a 5-second quiet window with a 30-second hard cap.
6. Worker returns evidence and keeps or closes the profile according to host command.

## 6. Network body policy

Bodies are read only when content type or URL indicates manifest/JSON/text and only below configured size. Binary segments are never buffered for analysis. Authorization, Cookie and signed query values are redacted before event creation.

## 7. Cancellation and crash

Cancellation closes pages and context, then browser. If Playwright hangs, the worker kills only its browser process tree. If the worker dies, the host recycles it and marks the browser operation interrupted.

## v4.0 secure browser baseline

The default is an ephemeral MediaTrace-owned profile. Saved login profiles require explicit opt-in, a visible active-profile indicator and a clear-data action. The normal Chrome/Edge profile is never attached or copied.

Required Playwright options: `accept_downloads=false`, `chromium_sandbox=true`, `ignore_https_errors=false`, `bypass_csp=false`, `service_workers="block"` and a minimal environment allowlist. `--no-sandbox`, remote-debugging flags, extension loading, arbitrary arguments, default HAR/trace/video recording and ambient proxy variables are forbidden. A site-specific service-worker exception requires a reviewed first-party adapter and visible approval.

Every main-frame, iframe, popup, redirect and media request passes the host `NetworkTargetPolicy`; unknown/private/link-local/loopback targets fail closed outside explicit developer fixtures.
