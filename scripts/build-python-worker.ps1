[CmdletBinding()]
param(
    [string]$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')),
    [string]$OutputRoot = (Join-Path $RepositoryRoot 'artifacts/python-worker'),
    # Skip the source-level ruff/pyright/pytest/pip-audit gates and go straight to the
    # PyInstaller build + packaged-worker smoke test. Intended for the release workflow,
    # where CI already runs those exact gates on every push to the released commit; the
    # coverage-instrumented pytest here is additionally flaky on timing-sensitive
    # browser-analyzer tests (coverage overhead shifts real-browser event timing), so
    # re-running it during packaging is both redundant and unreliable. Defaults off, so
    # manual/dev runs still validate. The package-level smoke test always runs.
    [switch]$SkipValidation
)
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion -lt [Version]'7.4') { throw 'PowerShell 7.4 or newer is required.' }
Set-StrictMode -Version Latest
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv 0.10.0 is required.' }
# uv --version always appends a build commit hash and date (e.g. "uv 0.10.0
# (0ba432459 2026-02-05)"), so an exact-equality check against the bare "uv 0.10.0"
# literal can never pass for any real uv build - this script had never actually been
# run before GOAL 13, which is how that went unnoticed. -like tolerates the suffix
# while still requiring the exact locked version number.
if ((uv --version) -notlike 'uv 0.10.0 *') { throw 'Locked uv version 0.10.0 is required.' }

function Invoke-Uv([string[]]$Arguments, [string]$FailureMessage) {
    & uv @Arguments
    if ($LASTEXITCODE -ne 0) { throw $FailureMessage }
}

$pythonRoot = Join-Path $RepositoryRoot 'python'
Push-Location $pythonRoot
try {
    if (-not (Test-Path 'uv.lock')) { throw 'uv.lock is required. Run and review uv lock first.' }

    # The packages MediaTrace.Worker.spec actually bundles into the shipped executable
    # (collect_all/copy_metadata targets) plus the PyInstaller build tool itself must
    # come from wheels only - never built from source for a release. This is narrower
    # than a blanket --no-build: reuse (compliance group, used later for the license
    # report, never bundled into the worker) ships no Windows wheel at all on PyPI, only
    # an sdist, so a blanket UV_NO_BUILD=1 across --all-groups made this sync fail
    # every time it was attempted - which is exactly why it had never actually been run
    # end-to-end before GOAL 13. Building reuse's pure-Python sdist needs no compiler and
    # poses no reproducibility risk for the shipped worker, since it never ships in it.
    $releaseCriticalPackages = @(
        'yt-dlp', 'streamlink', 'playwright', 'm3u8', 'selectolax',
        'pydantic', 'pydantic-settings', 'pyinstaller', 'pyinstaller-hooks-contrib'
    )
    $syncArguments = @('sync', '--frozen', '--all-groups', '--no-install-project')
    foreach ($package in $releaseCriticalPackages) { $syncArguments += @('--no-build-package', $package) }
    Invoke-Uv -Arguments $syncArguments -FailureMessage 'Frozen wheel-only sync failed.'

    $env:PYTHONPATH = (Join-Path $pythonRoot 'src')
    if (-not $SkipValidation) {
        Invoke-Uv -Arguments @('run', '--no-sync', 'ruff', 'format', '--check', '.') -FailureMessage 'Ruff format check failed.'
        Invoke-Uv -Arguments @('run', '--no-sync', 'ruff', 'check', '.') -FailureMessage 'Ruff lint failed.'
        Invoke-Uv -Arguments @('run', '--no-sync', 'pyright') -FailureMessage 'Pyright failed.'
        Invoke-Uv -Arguments @('run', '--no-sync', 'pytest', '--cov=mediatrace_worker', '--cov-report=xml') -FailureMessage 'Pytest failed.'
        Invoke-Uv -Arguments @('run', '--no-sync', 'pip-audit', '--strict') -FailureMessage 'pip-audit failed.'
    }
    else {
        Write-Output 'SkipValidation set: skipping ruff/pyright/pytest/pip-audit (CI validates); building worker + smoke test only.'
    }

    Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
    Invoke-Uv -Arguments @('run', '--no-sync', 'pyinstaller', '--noconfirm', '--clean', 'MediaTrace.Worker.spec') `
        -FailureMessage 'PyInstaller worker build failed.'

    $workerDirectory = Join-Path $pythonRoot 'dist/MediaTrace.Worker'
    $workerExecutable = Join-Path $workerDirectory 'MediaTrace.Worker.exe'
    if (-not (Test-Path $workerExecutable)) { throw 'Packaged worker executable was not produced.' }

    New-Item -ItemType Directory -Force $OutputRoot | Out-Null
    $stagedWorker = Join-Path $OutputRoot 'worker'
    Remove-Item -Recurse -Force $stagedWorker -ErrorAction SilentlyContinue
    Copy-Item $workerDirectory $stagedWorker -Recurse -Force

    Invoke-Uv -Arguments @(
        'run', '--no-sync', 'python', (Join-Path $RepositoryRoot 'scripts/export-python-inventory.py'),
        (Join-Path $OutputRoot 'python-runtime-inventory.json'),
        '--lock', (Join-Path $pythonRoot 'uv.lock'),
        '--spec', (Join-Path $pythonRoot 'MediaTrace.Worker.spec')
    ) -FailureMessage 'Python runtime inventory generation failed.'

    Invoke-Uv -Arguments @(
        'run', '--no-sync', 'python', (Join-Path $RepositoryRoot 'scripts/smoke-test-packaged-worker.py'),
        (Join-Path $stagedWorker 'MediaTrace.Worker.exe')
    ) -FailureMessage 'Packaged worker smoke test failed.'
}
finally {
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    Pop-Location
}
