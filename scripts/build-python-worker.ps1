[CmdletBinding()]
param(
    [string]$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')),
    [string]$OutputRoot = (Join-Path $RepositoryRoot 'artifacts/python-worker')
)
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion -lt [Version]'7.4') { throw 'PowerShell 7.4 or newer is required.' }
Set-StrictMode -Version Latest
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv 0.10.0 is required.' }
if ((uv --version) -ne 'uv 0.10.0') { throw 'Locked uv version 0.10.0 is required.' }

function Invoke-Uv([string[]]$Arguments, [string]$FailureMessage) {
    & uv @Arguments
    if ($LASTEXITCODE -ne 0) { throw $FailureMessage }
}

$pythonRoot = Join-Path $RepositoryRoot 'python'
Push-Location $pythonRoot
try {
    if (-not (Test-Path 'uv.lock')) { throw 'uv.lock is required. Run and review uv lock first.' }

    # Release dependencies must be available as wheels. The local worker source is
    # intentionally not installed; PyInstaller reads it through the spec pathex.
    $env:UV_NO_BUILD = '1'
    $syncArguments = @('sync', '--frozen', '--all-groups', '--no-install-project')
    Invoke-Uv -Arguments $syncArguments -FailureMessage 'Frozen wheel-only sync failed.'

    $env:PYTHONPATH = (Join-Path $pythonRoot 'src')
    Invoke-Uv -Arguments @('run', '--no-sync', 'ruff', 'format', '--check', '.') -FailureMessage 'Ruff format check failed.'
    Invoke-Uv -Arguments @('run', '--no-sync', 'ruff', 'check', '.') -FailureMessage 'Ruff lint failed.'
    Invoke-Uv -Arguments @('run', '--no-sync', 'pyright') -FailureMessage 'Pyright failed.'
    Invoke-Uv -Arguments @('run', '--no-sync', 'pytest', '--cov=mediatrace_worker', '--cov-report=xml') -FailureMessage 'Pytest failed.'
    Invoke-Uv -Arguments @('run', '--no-sync', 'pip-audit', '--strict') -FailureMessage 'pip-audit failed.'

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
    Remove-Item Env:UV_NO_BUILD -ErrorAction SilentlyContinue
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    Pop-Location
}
