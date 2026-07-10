[CmdletBinding()]
param([switch]$LockedRestore = $true)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($PSVersionTable.PSVersion -lt [Version]'7.4') { throw 'PowerShell 7.4 or newer is required.' }
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) { throw '.NET SDK was not found.' }
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv 0.10.0 was not found.' }
if ((uv --version) -ne 'uv 0.10.0') { throw 'Locked uv version 0.10.0 is required.' }
$root = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
python (Join-Path $PSScriptRoot 'validate-design-bundle.py')
Push-Location $root
try {
    if ($LockedRestore) { dotnet restore MediaTrace.slnx --locked-mode } else { dotnet restore MediaTrace.slnx }
    dotnet build MediaTrace.slnx -c Release --no-restore
    dotnet test MediaTrace.slnx -c Release --no-build
    Push-Location (Join-Path $root 'python')
    try {
        $env:UV_NO_BUILD = '1'
        uv sync --frozen --all-groups --no-install-project
        uv run --no-sync ruff format --check .
        uv run --no-sync ruff check .
        uv run --no-sync pyright
        uv run --no-sync pytest
    }
    finally {
        Remove-Item Env:UV_NO_BUILD -ErrorAction SilentlyContinue
        Pop-Location
    }
}
finally { Pop-Location }
