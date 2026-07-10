# Final correction matrix

This matrix records how the independent v3.1 design and private-security findings were resolved in v4.0.

| Finding | v4.0 resolution | Primary evidence |
|---|---|---|
| Incompatible .NET target-framework graph | `PythonBridge` and `Downloads` plus their tests target `net10.0-windows` | `scripts/bootstrap-repository.ps1` |
| Streamlink absent from contracts | Canonical enum registry includes Streamlink for analysis and download | `contracts/enum-registry-v1.json` |
| Fresh-source policy lost between layers | Policy is mandatory in host `DownloadPlan`; worker receives a derived execution request | `contracts/download-plan-v1.schema.json`, `contracts/worker-execution-v1.schema.json` |
| Ambiguous secret transport | One mechanism only: ACL-restricted file lease descriptor | `29-ipc-protocol.md`, `38-private-v1-security-baseline.md` |
| IPC version contradiction | Explicit supported range, selected protocol and post-initialize validation | `python/src/mediatrace_worker/protocol/messages.py`, `python/src/mediatrace_worker/protocol/server.py` |
| HLS key semantics incorrect | Active encryption state is tracked; `METHOD=NONE` clears it | `06-manifest-and-format-analysis.md` |
| Framed IPC partial read | Exact-read loop plus fragmented-input tests | `python/src/mediatrace_worker/protocol/framing.py`, `python/tests/test_framing.py` |
| Concurrent IPC writes | Single asynchronous writer lock | `python/src/mediatrace_worker/protocol/framing.py` |
| Weak or incomplete redaction | Recursive sensitive-key filtering, URL query/userinfo removal, opaque paths and canary scan requirement | `python/src/mediatrace_worker/security/redaction.py`, `python/tests/test_redaction.py` |
| Browser insecure defaults unspecified | Downloads off, sandbox on, ephemeral profiles, service workers blocked, minimal environment | `python/src/mediatrace_worker/browser/security_defaults.py`, `config/appsettings.example.json` |
| SSRF policy fragmented | Central public-target policy and per-derived-resource validation requirements | `python/src/mediatrace_worker/security/network_policy.py`, `38-private-v1-security-baseline.md` |
| FFmpeg arbitrary protocol access | Plan-specific whitelist and dangerous-protocol rejection | `python/src/mediatrace_worker/tooling/ffmpeg_policy.py` |
| yt-dlp external plugins could auto-load | `YTDLP_NO_PLUGINS=1` is set before import and checked by self-test | `__main__.py`, `python/runtime_hooks/mediatrace_preimport.py` |
| Dependency graph not reproducible | Public-index `uv.lock`, frozen sync and fixed uv version | `python/uv.lock`, `scripts/build-python-worker.ps1` |
| Ambient proxy/certificate/Python variables inherited | HTTPX `trust_env=False` and child-process environment allowlist | `python/src/mediatrace_worker/http/client_factory.py`, `python/src/mediatrace_worker/tooling/process_runner.py` |
| Worker received final destination | Worker contract contains only a host-created staging directory | `contracts/worker-execution-v1.schema.json` |
| External plugin and Deno attack surface | Both removed from Private v1; first-party adapters are explicit | `31-python-plugin-sdk.md`, `python/src/mediatrace_worker/adapters/registry.py` |
| Worker over-described as sandbox | Documents explicitly state same-user capability isolation, not OS security isolation | `22-threat-model.md`, `38-private-v1-security-baseline.md` |
| PowerShell requirement understated | PowerShell 7.4 or newer is checked by scripts | `scripts/bootstrap-repository.ps1`, `scripts/build-python-worker.ps1` |
| Build/test caches included in bundle | Validator rejects transient directories; final bundle excludes them | `scripts/validate-design-bundle.py` |
| Redundant database uniqueness constraint | Removed from canonical schema and migration | `database/schema.sql`, `database/migrations/0001_initial.sql` |

## Deferred Windows evidence

The following are not design omissions; they require a Windows 11 x64 execution environment and remain mandatory release gates:

- `MediaTrace.slnx` creation, NuGet restore, build and tests with .NET SDK 10.0.301.
- Windows Job Object assignment and full descendant termination.
- PyInstaller onedir output using CPython 3.13.14 and the locked Windows wheels.
- Locked Playwright Chromium acquisition and secure-launch smoke test.
- Approved FFmpeg/FFprobe build selection, hash recording and protocol-policy integration test.
- Clean-VM installation, authenticated-browser-session isolation and uninstall residue inspection.
