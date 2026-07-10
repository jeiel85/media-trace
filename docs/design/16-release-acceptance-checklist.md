# 16. Release Acceptance Checklist

## Product and policy

- [ ] All MUST requirements have mapped passing evidence.
- [ ] DRM/encryption/CAPTCHA/stealth regression tests pass.
- [ ] UI clearly distinguishes discovered, eligible and protected media.

## .NET host

- [ ] locked restore/build/test pass;
- [ ] migrations and startup recovery pass;
- [ ] DPAPI/redaction/path/process architecture tests pass;
- [ ] accessibility and Korean/English parity pass.

## Python worker

- [ ] `uv sync --frozen --all-groups` succeeds;
- [ ] Ruff/Pyright/pytest/Hypothesis pass;
- [ ] protocol, handshake, crash, cancellation and backpressure tests pass;
- [ ] yt-dlp, Streamlink, static, HLS, DASH and Playwright local fixtures pass;
- [ ] packaged worker runs on a machine without Python;
- [ ] PyInstaller output is onedir.

## Supply chain

- [ ] NuGet locks and `uv.lock` committed;
- [ ] Windows x64 frozen Python sync passes with third-party source builds disabled;
- [ ] packaged worker framing/handshake smoke test passes without system Python;
- [ ] worker/package/browser/tool hashes recorded;
- [ ] pip-audit and NuGet audit pass or approved waivers exist;
- [ ] SBOMs and third-party notices are complete;
- [ ] exact FFmpeg build license reviewed;
- [ ] Deno/EJS and external plugin runtimes are absent.

## Package

- [ ] clean Windows VM install/start/self-test/download/uninstall pass;
- [ ] tampered worker/tool is rejected;
- [ ] logs and diagnostic ZIP pass secret canary scan;
- [ ] final release manifest and checksums generated.


## Private-v1 mandatory security closure

- [ ] All GOAL 14 issues MT-135 through MT-144 are complete.
- [ ] Redaction canary corpus leaves no original secret in logs/diagnostics.
- [ ] Browser starts with secure snapshot and an ephemeral profile.
- [ ] SSRF and nested-manifest target tests pass.
- [ ] FFmpeg/FFprobe protocol-confusion tests pass.
- [ ] yt-dlp external plugin self-test passes.
- [ ] Worker contract cannot express final user destination.
- [ ] Job Object kills Chromium/FFmpeg descendants on cancel and host crash.
- [ ] `uv.lock`, NuGet locks and tool hashes are frozen and audited.
- [ ] Clean Windows 11 x64 VM gate passes.
