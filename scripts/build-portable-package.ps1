[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string]$PythonWorkerDirectory,
    [Parameter(Mandatory)] [string]$PythonWorkerVersion,
    [Parameter(Mandatory)] [string]$FfmpegBinDirectory,
    [Parameter(Mandatory)] [string]$FfmpegVersion,
    [Parameter(Mandatory)] [string]$ChromiumChromeWin64Directory,
    [Parameter(Mandatory)] [string]$ChromiumRevision,
    [Parameter(Mandatory)] [string]$UvDirectory,
    [Parameter(Mandatory)] [string]$UvVersion,
    # Assembly version stamped into MediaTrace.App.exe so the running build reports the version it
    # actually shipped (the update check reads Assembly.Version). The release workflow passes the tag
    # version; when omitted the csproj <Version> default (dev builds) is used.
    [string]$AppVersion = '',
    [string]$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')),
    [string]$OutputRoot = (Join-Path $RepositoryRoot 'artifacts/portable-package/MediaTrace')
)
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion -lt [Version]'7.4') { throw 'PowerShell 7.4 or newer is required.' }
Set-StrictMode -Version Latest

# Assembles the release layout from 13-packaging-and-toolchain.md: a self-contained WPF host
# plus the four externally-provisioned tools, laid out exactly as ToolchainLockVerifier and the
# real config/toolchain-lock.json describe (worker/, tools/ffmpeg/bin/, browsers/chromium/
# chrome-win64/, tools/uv/) so the shipped lock file's executableRelativePath entries resolve
# unchanged against this package. No code-signing certificate exists in this environment, so
# this produces an unsigned portable folder only - not a signed MSI/MSIX installer.

Write-Output 'Publishing self-contained MediaTrace.App (win-x64)...'
$publishDir = Join-Path $RepositoryRoot 'artifacts/portable-package/_publish'
Remove-Item -Recurse -Force $publishDir -ErrorAction SilentlyContinue
# Self-contained -r win-x64 pulls RID-specific runtime packages that the committed,
# RID-agnostic packages.lock.json doesn't list, which trips RestoreLockedMode (enabled
# when CI=true, see Directory.Build.props). Relax locked mode for this publish only; the
# non-RID packages still resolve to their locked versions and the committed lock stays put.
# [string[]] is required: PowerShell unwraps a single-element array to a scalar string, and
# splatting a string (@versionArgs) enumerates it character-by-character, so dotnet received
# "- p : V e r s i o n = 0 . 2 . 0" and MSBuild failed with MSB1001. The cast keeps it an array.
[string[]]$versionArgs = if ($AppVersion) { @("-p:Version=$AppVersion") } else { @() }
dotnet publish (Join-Path $RepositoryRoot 'src/MediaTrace.App/MediaTrace.App.csproj') `
    -c Release -r win-x64 --self-contained true -p:RestoreLockedMode=false @versionArgs -o $publishDir
if ($LASTEXITCODE -ne 0) { throw 'dotnet publish failed.' }

Write-Output "Assembling portable package at $OutputRoot ..."
Remove-Item -Recurse -Force $OutputRoot -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
Copy-Item (Join-Path $publishDir '*') $OutputRoot -Recurse -Force

function Copy-ToolDirectory([string]$Source, [string]$RelativeDestination) {
    $destination = Join-Path $OutputRoot $RelativeDestination
    New-Item -ItemType Directory -Force -Path (Split-Path $destination -Parent) | Out-Null
    Copy-Item $Source $destination -Recurse -Force
}

Copy-ToolDirectory -Source $PythonWorkerDirectory -RelativeDestination 'worker'
Copy-ToolDirectory -Source $FfmpegBinDirectory -RelativeDestination 'tools/ffmpeg/bin'
Copy-ToolDirectory -Source $ChromiumChromeWin64Directory -RelativeDestination 'browsers/chromium/chrome-win64'
Copy-ToolDirectory -Source $UvDirectory -RelativeDestination 'tools/uv'

# Bundle the SQLite migrations next to the app. On an end-user machine there is no repo
# MediaTrace.slnx above the unzipped folder, so App.ResolveMigrationsDirectory reads
# <app>/migrations; without these files the host throws DirectoryNotFoundException at startup
# before its window appears (i.e. the app looks like it does nothing).
$migrationsSource = Join-Path $RepositoryRoot 'database/migrations'
$migrationsDest = Join-Path $OutputRoot 'migrations'
New-Item -ItemType Directory -Force -Path $migrationsDest | Out-Null
$migrationFiles = Get-ChildItem (Join-Path $migrationsSource '*.sql') -ErrorAction SilentlyContinue
if (-not $migrationFiles) { throw "No migration .sql files found under $migrationsSource" }
Copy-Item $migrationFiles.FullName $migrationsDest -Force

New-Item -ItemType Directory -Force -Path (Join-Path $OutputRoot 'licenses') | Out-Null
$noticesPath = Join-Path $OutputRoot 'THIRD_PARTY_NOTICES.txt'
if (-not (Test-Path $noticesPath)) {
    'TODO(MT-133): merged SBOM-derived third-party notices have not been generated yet.' |
        Set-Content -Path $noticesPath -Encoding utf8
}

Write-Output 'Generating package-local toolchain-lock.json against the staged layout...'
& (Join-Path $PSScriptRoot 'generate-toolchain-lock.ps1') `
    -PythonWorkerDirectory (Join-Path $OutputRoot 'worker') `
    -PythonWorkerVersion $PythonWorkerVersion `
    -FfmpegExecutablePath (Join-Path $OutputRoot 'tools/ffmpeg/bin/ffmpeg.exe') `
    -FfprobeExecutablePath (Join-Path $OutputRoot 'tools/ffmpeg/bin/ffprobe.exe') `
    -FfmpegVersion $FfmpegVersion `
    -ChromiumDirectory (Join-Path $OutputRoot 'browsers/chromium/chrome-win64') `
    -ChromiumExecutableRelativePath 'chrome-win64/chrome.exe' `
    -ChromiumRevision $ChromiumRevision `
    -UvExecutablePath (Join-Path $OutputRoot 'tools/uv/uv.exe') `
    -UvVersion $UvVersion `
    -RepositoryRoot $RepositoryRoot `
    -OutputPath (Join-Path $OutputRoot 'config/toolchain-lock.json')

$fileCount = (Get-ChildItem $OutputRoot -Recurse -File).Count
$sizeBytes = (Get-ChildItem $OutputRoot -Recurse -File | Measure-Object -Property Length -Sum).Sum
Write-Output ("Portable package assembled: {0} files, {1:N1} MB at {2}" -f $fileCount, ($sizeBytes / 1MB), $OutputRoot)
