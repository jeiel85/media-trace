# Final validation report — v4.0

## Result

The portable design/scaffold checks available in the current environment pass. The bundle is ready to enter GOAL 0 on Windows, subject to the Windows-only gates listed below.

## Executed validation

| Check | Result |
|---|---|
| Design validator: JSON, TOML, XML, JSON Schema examples, SQLite schema/migration, traceability, security invariants, document references and manifest | PASS |
| Requirements represented in traceability matrix | 120 |
| Implementation backlog issues | 85 |
| Acceptance tests | 70 |
| Python unit/integration scaffold tests | 39 passed |
| Python branch-aware coverage gate | 84.45%, minimum 80% satisfied |
| Ruff 0.15.21 format check | PASS |
| Ruff 0.15.21 lint | PASS |
| Pyright 1.1.411 strict analysis | 0 errors, 0 warnings |
| Framed IPC initialize/shutdown smoke test against the source worker | PASS |
| `uv.lock` TOML and project freshness check | PASS, 127 packages resolved |
| Internal package-mirror URL and credential scan | PASS |
| Cache/venv/build artifact exclusion | PASS after cleanup |

## Test environment

- Linux x86-64 execution environment.
- CPython 3.13.5 was used for executable Python tests.
- The product baseline remains CPython 3.13.14; that exact patch version must be used by the Windows packaging gate.
- The source-worker smoke test used the real framed-stdio server through a temporary executable wrapper. It did not claim to validate a PyInstaller Windows executable.
- The lock was resolved from the declared project graph, then normalized to the public PyPI and `files.pythonhosted.org` URLs. An offline freshness check against the public-index identity passed.

## Security corrections verified by tests or static gates

- Exact framed reads and serialized writes.
- Initialization and negotiated-protocol enforcement.
- Wrong-direction, duplicate-ID and unknown-method rejection.
- Recursive redaction, URL userinfo/fragment removal, query-value masking and bare-token masking.
- Case-insensitive ambient proxy rejection.
- Approved-host enforcement and non-public IP rejection even for an approved hostname.
- HTTPX `trust_env=False`.
- Browser downloads disabled, Chromium sandbox enabled and service workers blocked by default.
- Dangerous FFmpeg protocol rejection and allowlist generation.
- yt-dlp external plugin disablement before import.
- Bounded child-process output, timeout and cancellation behavior.
- Worker staging-directory-only contract and host-owned final output.

## Mandatory Windows 11 x64 gates not executed here

The following evidence is still required before authenticated real-site testing or release approval:

1. Run `scripts/bootstrap-repository.ps1` under PowerShell 7.4 or newer.
2. Restore, build and test `MediaTrace.slnx` with .NET SDK 10.0.301.
3. Generate and commit NuGet `packages.lock.json`; validate `--locked-mode` and vulnerability audit.
4. Use CPython 3.13.14 and uv 0.10.0 to perform the frozen Windows wheel sync.
5. Build the PyInstaller **onedir** worker and run `scripts/smoke-test-packaged-worker.py` against `MediaTrace.Worker.exe`.
6. Acquire the locked Playwright Chromium revision, record its directory manifest and verify secure launch options.
7. Select the approved FFmpeg/FFprobe Windows build, record exact configure/license information and SHA-256 values.
8. Verify Windows Job Object kill-on-close behavior for worker, Chromium and media-tool descendants.
9. Run redaction-canary, SSRF, DNS rebinding, redirect, manifest-protocol and final-output-boundary integration tests.
10. Install and uninstall in a clean Windows VM and inspect browser profiles, temporary leases, logs and residual files.

Until these gates pass, the correct status is **implementation-ready design**, not release-approved binary.
