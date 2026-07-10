# 23. Implementation Start Guide — v4.0

## Mandatory workstation baseline

- Windows 11 x64
- PowerShell 7.4 or newer
- .NET SDK 10.0.301 selected by `global.json`
- uv 0.10.0 verified against an approved SHA-256
- Git with a private remote

## Start sequence

```powershell
pwsh -File .\scripts\validate-repository.ps1
pwsh -File .\scripts\bootstrap-repository.ps1 -Destination D:\Project\MediaTrace
cd D:\Project\MediaTrace
dotnet restore MediaTrace.slnx --locked-mode
dotnet build MediaTrace.slnx -c Debug --no-restore
cd python
uv sync --frozen --all-groups --no-install-project
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pyright
uv run --no-sync pytest
```

The committed `uv.lock` is authoritative. Do not run `uv lock --upgrade` during normal bootstrap. Dependency changes require a reviewed update commit, audit and Windows wheel-only verification.

## Security sequence before real sites

Complete GOAL 14 through redaction canaries, secure Playwright defaults, SSRF tests, FFmpeg protocol tests, yt-dlp no-plugin self-test, worker-output lease tests and Job Object descendant termination. Until then use only the local fixture server and synthetic media.

## Final approval

A clean Windows VM must pass bootstrap, locked restore, build, C#/Python tests, PyInstaller onedir smoke test, Chromium/FFmpeg hash verification, process-tree cancellation/host-crash tests and an offline uninstall/cleanup check.
