# 30. Python Packaging and Dependency Policy

## Runtime baseline

Release 1.0 pins CPython **3.13.14**. Python 3.14 is newer, but 3.13 is selected as the first-release compatibility baseline for binary wheels, extractor ecosystem and packaging stability. Upgrade requires the full worker fixture and packaging matrix.

## Development workflow

```powershell
uv python install 3.13.14
uv lock
$env:UV_NO_BUILD = '1'
uv sync --frozen --all-groups --no-install-project
# Optional reviewed EJS build: add --extra youtube-ejs
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
uv run pip-audit --strict
```

`uv.lock` is generated once, reviewed and committed. Release and CI never resolve newer versions implicitly. Windows release sync disables third-party source builds; every bundled dependency must be available as a reviewed wheel.

## Dependency groups

- runtime: extraction, browser, parsing, protocol and download libraries;
- test: pytest/Hypothesis/respx/coverage;
- quality: Ruff/Pyright;
- packaging: PyInstaller and hooks;
- compliance: pip-audit, CycloneDX, pip-licenses, REUSE.

## Packaging

Use PyInstaller **onedir** with `python/MediaTrace.Worker.spec`. The spec explicitly collects yt-dlp extractors, Streamlink plugins, Playwright driver data and distribution metadata. The directory contains the worker executable, Python libraries, approved plugins and license files. The build script checks each quality command independently, exports the runtime package inventory with lock/spec hashes, and executes a bounded framed-protocol smoke test against the staged executable. Playwright Chromium and FFmpeg are separate versioned runtime directories so they can be audited and repaired independently.

## Reproducibility

A release records:

- CPython version and distribution source;
- `uv.lock` SHA-256;
- installed package inventory with wheel hashes;
- PyInstaller version/spec hash;
- worker directory manifest;
- Playwright package and browser revision;
- external binary hashes;
- SBOM and notices.

## Update policy

Extractor updates are not automatic in release 1.0. A maintenance build updates the lock, runs offline fixtures, selected manual site smoke tests, protected-media regression tests, packaging tests and then publishes a new signed package.

## v4.0 frozen private-v1 policy

`uv` is pinned to 0.10.0 and is itself hash-verified before use. `python/uv.lock` is included and must be regenerated only through a reviewed dependency-update change. Release sync is `uv sync --frozen --all-groups --no-install-project` with source builds disabled.

External entry-point plugins, `pluggy`, `yt-dlp-ejs`, Deno and dynamic installation are absent from private v1. The worker sets `YTDLP_NO_PLUGINS=1` before importing yt-dlp. PyInstaller uses a pre-import runtime hook and onedir output.
