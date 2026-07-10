# 34. Python Quality Gates

## Mandatory local/CI commands

Run from the repository root:

```powershell
Push-Location .\python
try {
    $env:UV_NO_BUILD = '1'
    uv sync --frozen --all-groups --no-install-project
    $env:PYTHONPATH = (Resolve-Path .\src)
    uv run --no-sync ruff format --check .
    uv run --no-sync ruff check .
    uv run --no-sync pyright
    uv run --no-sync pytest --cov=mediatrace_worker --cov-report=xml
    uv run --no-sync pip-audit --strict
}
finally {
    Remove-Item Env:UV_NO_BUILD -ErrorAction SilentlyContinue
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    Pop-Location
}
python .\scripts\validate-design-bundle.py
```

The release script checks the exit code after **each** tool invocation. A later successful command must never hide an earlier failure. Private v1 has no EJS/Deno extra and the build script exposes no optional runtime switch.

## Static policy

- Python 3.13 syntax;
- full type annotations on public functions;
- Pyright strict for worker source;
- Ruff security and bugbear rule sets where compatible;
- no blanket `# type: ignore` or `noqa` without code and reason;
- no `subprocess(..., shell=True)`;
- no unbounded `read()`, queue or JSON recursion on untrusted content;
- no `eval`, `exec`, `pickle` or unsafe YAML;
- release sync refuses third-party source builds;
- packaged worker smoke tests run without system Python or inherited `PYTHONPATH`.

## Coverage priorities

Coverage percentage alone is not the gate. Required branch tests cover framing, cancellation, bounded process output, redaction, protection signals, candidate merge, engine fallback, browser session cleanup and external-tool failure.

## Property tests

Hypothesis strategies generate URLs, query strings, headers, partial frames, HLS tags, DASH trees, file names and candidate sets. Every discovered counterexample becomes a fixed regression fixture.

## v4.0 additional gates

The Python gate includes partial-read and concurrent-frame tests, protocol range/direction/duplicate-ID tests, redaction canary corpus, SSRF literal/DNS/redirect/nested-manifest tests, FFmpeg protocol-confusion tests, yt-dlp no-plugin self-test, Playwright option snapshot and `uv.lock` frozen sync. Cache/build/venv directories in the design ZIP are a validation failure.
