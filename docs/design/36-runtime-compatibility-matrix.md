# 36. Runtime Compatibility and Open-Source Upgrade Matrix

## 1. Supported release matrix

| Dimension | Release 1.0 requirement |
|---|---|
| OS | Windows 11 x64 |
| Host | .NET 10 WPF, x64 |
| Worker interpreter | CPython 3.13.14, bundled by PyInstaller |
| Python distribution build | uv-managed interpreter for development/build |
| Python dependencies | frozen `uv.lock`; reviewed Windows x64 wheels only |
| Browser | Chromium revision matched to locked Playwright 1.61.0 |
| Media tools | exact reviewed FFmpeg/FFprobe build and hashes |

## 2. Compatibility gates

A dependency is not approved merely because resolution succeeds. Windows CI must prove:

1. frozen sync with third-party source builds disabled;
2. import/self-test of every runtime module;
3. PyInstaller collection of dynamic modules and distribution metadata;
4. packaged worker initialization with an empty system Python/PYTHONPATH;
5. Playwright browser launch from the staged browser directory;
6. FFmpeg/FFprobe execution from the locked tool directory;
7. SBOM/license inventory agreement with the packaged directory;
8. tamper detection for worker, browser manifest and native tools.

## 3. Upgrade classes

| Class | Examples | Required validation |
|---|---|---|
| extractor patch | yt-dlp maintenance release | extractor fixtures, selected site smoke tests, EJS check |
| browser package/revision | Playwright | browser fixtures, profile migration, packaged launch |
| parser patch | m3u8, selectolax, lxml, ijson | malformed/limit/protection/property tests |
| protocol/model | Pydantic, worker contracts | cross-language contract vectors, schema version review |
| packaging | CPython, uv, PyInstaller | clean-VM build/install, wheel and hidden-import audit |
| native media tool | FFmpeg/FFprobe | license/config review, mux/probe fixtures, hash lock |
| plugin ecosystem | Streamlink/plugin package | plugin allowlist, fixture mapping, fallback behavior |

## 4. Upgrade workflow

1. Create one dependency-update branch and issue.
2. Change direct constraints deliberately; do not run broad unreviewed upgrade commands.
3. Regenerate `uv.lock` with an explicit cutoff date recorded in the issue.
4. Review added/removed distributions, wheels, hashes and licenses.
5. Run wheel-only frozen sync on Windows x64.
6. Run Python and C# offline suites.
7. Build PyInstaller worker and run packaged smoke tests.
8. Provision matching Chromium and rerun browser tests when Playwright changes.
9. Run manually selected external-site tests without recording secrets.
10. Regenerate inventory, SBOM, notices and toolchain lock.
11. Record evidence and rollback version in `IMPLEMENTATION_STATUS.md`.

## 5. Fallback and removal policy

Every runtime dependency has a replacement owner and removal trigger. A project is reevaluated when it becomes unmaintained, loses Windows wheels, changes license incompatibly, repeatedly introduces critical vulnerabilities, or forces policy-violating behavior.

The preferred response is adapter replacement or capability degradation. The host must remain usable for queue/history/settings even when an analyzer capability is disabled.

## 6. Dependency-count principle

“Use open source aggressively” means maximizing reused, tested capability—not maximizing package count. A package is accepted only when it removes meaningful custom protocol/parser/tooling code and its maintenance, packaging, license and attack-surface cost is lower than the custom alternative.
