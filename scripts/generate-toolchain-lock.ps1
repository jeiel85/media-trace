[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string]$PythonWorkerDirectory,
    [Parameter(Mandatory)] [string]$PythonWorkerVersion,
    [Parameter(Mandatory)] [string]$FfmpegExecutablePath,
    [Parameter(Mandatory)] [string]$FfprobeExecutablePath,
    [Parameter(Mandatory)] [string]$FfmpegVersion,
    [Parameter(Mandatory)] [string]$ChromiumDirectory,
    [Parameter(Mandatory)] [string]$ChromiumExecutableRelativePath,
    [Parameter(Mandatory)] [string]$ChromiumRevision,
    [Parameter(Mandatory)] [string]$UvExecutablePath,
    [Parameter(Mandatory)] [string]$UvVersion,
    [string]$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')),
    [string]$OutputPath = (Join-Path $RepositoryRoot 'config/toolchain-lock.json')
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Canonical "directory-manifest" hash: SHA-256 over a sorted (path,sha256) manifest of every
# file in a tool's install directory. Must stay byte-identical with the C# reimplementation in
# MediaTrace.Tooling's ToolchainLockVerifier - both walk the same directory root (the directory
# that directly contains the tool's executable) and hash the same "{relativePath}\n{sha256}\n"
# canonical text, sorted ordinally by relative path.
function Get-DirectoryManifestHash([string]$RootDirectory) {
    $root = (Resolve-Path $RootDirectory).Path
    $entries = Get-ChildItem -Path $root -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($root.Length + 1) -replace '\\', '/'
        $fileHash = (Get-FileHash -Path $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        [PSCustomObject]@{ Relative = $relative; Sha256 = $fileHash }
    }
    $sorted = @($entries)
    [Array]::Sort($sorted, [Comparison[object]]{
        param($a, $b)
        [string]::CompareOrdinal($a.Relative, $b.Relative)
    })
    $canonical = -join ($sorted | ForEach-Object { "$($_.Relative)`n$($_.Sha256)`n" })
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($canonical)
    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
        return [System.BitConverter]::ToString($sha256.ComputeHash($bytes)).Replace('-', '').ToLowerInvariant()
    } finally {
        $sha256.Dispose()
    }
}

function Get-FileManifestHash([string]$FilePath) {
    return (Get-FileHash -Path $FilePath -Algorithm SHA256).Hash.ToLowerInvariant()
}

$generatedAtUtc = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ss.fffZ')

$tools = @(
    [ordered]@{
        id                       = 'python-worker'
        kind                     = 'managed-worker'
        required                 = $true
        version                  = $PythonWorkerVersion
        executableRelativePath   = 'worker/MediaTrace.Worker.exe'
        source                   = [ordered]@{ distribution = 'application-bundle'; url = $null }
        integrity                = [ordered]@{
            algorithm = 'SHA-256'
            scope     = 'directory-manifest'
            sha256    = Get-DirectoryManifestHash -RootDirectory $PythonWorkerDirectory
        }
        license                  = [ordered]@{
            spdxExpression = 'LicenseRef-MediaTrace-Private'
            noticePath     = 'licenses/MediaTrace.Worker.txt'
        }
    },
    [ordered]@{
        id                       = 'ffmpeg'
        kind                     = 'native-tool'
        required                 = $true
        version                  = $FfmpegVersion
        executableRelativePath   = 'tools/ffmpeg/bin/ffmpeg.exe'
        source                   = [ordered]@{
            distribution = 'verified-download'
            url          = 'https://www.gyan.dev/ffmpeg/builds/'
        }
        integrity                = [ordered]@{
            algorithm = 'SHA-256'
            scope     = 'file'
            sha256    = Get-FileManifestHash -FilePath $FfmpegExecutablePath
        }
        license                  = [ordered]@{
            # gyan.dev "full" builds are configured with --enable-gpl --enable-version3 and
            # bundle GPL-only codecs (libx264/libx265/...): GPL-3.0-or-later, not LGPL. This is
            # a release-blocking decision ADR-0009 flags explicitly - a "shared"/LGPL build is
            # required before any public/redistributed release; this lock currently records the
            # GPL "full" build present on the authoring workstation for dev-time verification.
            spdxExpression = 'GPL-3.0-or-later'
            noticePath     = 'licenses/ffmpeg.txt'
        }
    },
    [ordered]@{
        id                       = 'ffprobe'
        kind                     = 'native-tool'
        required                 = $true
        version                  = $FfmpegVersion
        executableRelativePath   = 'tools/ffmpeg/bin/ffprobe.exe'
        source                   = [ordered]@{
            distribution = 'verified-download'
            url          = 'https://www.gyan.dev/ffmpeg/builds/'
        }
        integrity                = [ordered]@{
            algorithm = 'SHA-256'
            scope     = 'file'
            sha256    = Get-FileManifestHash -FilePath $FfprobeExecutablePath
        }
        license                  = [ordered]@{
            spdxExpression = 'GPL-3.0-or-later'
            noticePath     = 'licenses/ffmpeg.txt'
        }
    },
    [ordered]@{
        id                       = 'chromium'
        kind                     = 'browser'
        required                 = $true
        version                  = $ChromiumRevision
        executableRelativePath   = "browsers/chromium/$ChromiumExecutableRelativePath"
        source                   = [ordered]@{
            distribution = 'playwright-managed'
            url          = 'https://playwright.download.prss.microsoft.com/dbazure/download/playwright'
        }
        integrity                = [ordered]@{
            algorithm = 'SHA-256'
            scope     = 'directory-manifest'
            sha256    = Get-DirectoryManifestHash -RootDirectory $ChromiumDirectory
        }
        license                  = [ordered]@{
            spdxExpression = 'BSD-3-Clause AND LicenseRef-Chromium-ThirdParty'
            noticePath     = 'licenses/chromium.txt'
        }
    },
    [ordered]@{
        id                       = 'uv'
        kind                     = 'build-tool'
        required                 = $true
        version                  = $UvVersion
        executableRelativePath   = 'tools/uv/uv.exe'
        source                   = [ordered]@{
            distribution = 'verified-download'
            url          = "https://github.com/astral-sh/uv/releases/tag/$UvVersion"
        }
        integrity                = [ordered]@{
            algorithm = 'SHA-256'
            scope     = 'file'
            sha256    = Get-FileManifestHash -FilePath $UvExecutablePath
        }
        license                  = [ordered]@{
            spdxExpression = 'Apache-2.0 OR MIT'
            noticePath     = 'licenses/uv.txt'
        }
    }
)

$manifest = [ordered]@{
    '$schema'       = '../contracts/toolchain-lock.schema.json'
    schemaVersion   = 2
    mode            = 'locked'
    generatedAtUtc  = $generatedAtUtc
    tools           = $tools
}

$json = $manifest | ConvertTo-Json -Depth 10
New-Item -ItemType Directory -Force -Path (Split-Path $OutputPath -Parent) | Out-Null
[System.IO.File]::WriteAllText($OutputPath, $json + "`n", [System.Text.UTF8Encoding]::new($false))
Write-Output "Wrote $OutputPath"
