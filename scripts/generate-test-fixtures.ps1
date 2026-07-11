[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$FfmpegPath,
    [Parameter(Mandatory = $true)][string]$FfprobePath,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Invoke-Native([string]$FilePath, [string[]]$Arguments) {
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Native command failed with exit code ${LASTEXITCODE}: $FilePath $($Arguments -join ' ')"
    }
}

function Get-RelativeUnixPath([string]$Base, [string]$Path) {
    return [System.IO.Path]::GetRelativePath($Base, $Path).Replace('\', '/')
}

if (-not (Test-Path -LiteralPath $FfmpegPath -PathType Leaf)) { throw "FFmpeg not found: $FfmpegPath" }
if (-not (Test-Path -LiteralPath $FfprobePath -PathType Leaf)) { throw "FFprobe not found: $FfprobePath" }

$out = [System.IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $out) {
    $existing = @(Get-ChildItem -LiteralPath $out -Force)
    if ($existing.Count -gt 0 -and -not $Force) {
        throw "Output directory is not empty. Use -Force to replace generated fixtures: $out"
    }
    if ($Force) { Remove-Item -LiteralPath $out -Recurse -Force }
}
New-Item -ItemType Directory -Path $out | Out-Null
New-Item -ItemType Directory -Path (Join-Path $out 'hls/360p') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $out 'hls/720p') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $out 'dash') -Force | Out-Null

$common = @('-hide_banner','-loglevel','error','-nostdin','-y')
Invoke-Native $FfmpegPath ($common + @(
    '-f','lavfi','-i','testsrc2=size=640x360:rate=30:duration=8',
    '-f','lavfi','-i','sine=frequency=880:sample_rate=48000:duration=8',
    '-shortest','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-g','60',
    '-c:a','aac','-b:a','128k','-movflags','+faststart',
    (Join-Path $out 'sample-360p.mp4')
))
Invoke-Native $FfmpegPath ($common + @(
    '-f','lavfi','-i','testsrc2=size=1280x720:rate=30:duration=8',
    '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=8',
    '-shortest','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-g','60',
    '-c:a','aac','-b:a','128k','-movflags','+faststart',
    (Join-Path $out 'sample-720p.mp4')
))
Invoke-Native $FfmpegPath ($common + @('-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=8','-c:a','aac','-b:a','128k',(Join-Path $out 'audio-en.m4a')))
Invoke-Native $FfmpegPath ($common + @('-f','lavfi','-i','sine=frequency=554:sample_rate=48000:duration=8','-c:a','aac','-b:a','128k',(Join-Path $out 'audio-ko.m4a')))

Invoke-Native $FfmpegPath ($common + @('-i',(Join-Path $out 'sample-360p.mp4'),'-c','copy','-hls_time','2','-hls_playlist_type','vod','-hls_segment_filename',(Join-Path $out 'hls/360p/seg-%03d.ts'),(Join-Path $out 'hls/360p/index.m3u8')))
Invoke-Native $FfmpegPath ($common + @('-i',(Join-Path $out 'sample-720p.mp4'),'-c','copy','-hls_time','2','-hls_playlist_type','vod','-hls_segment_filename',(Join-Path $out 'hls/720p/seg-%03d.ts'),(Join-Path $out 'hls/720p/index.m3u8')))
@'
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360
360p/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2200000,RESOLUTION=1280x720
720p/index.m3u8
'@ | Set-Content -LiteralPath (Join-Path $out 'hls/master.m3u8') -Encoding utf8NoBOM

# FFmpeg's dash muxer resolves its default relative init/chunk segment-name templates
# against the process's current directory, not the manifest's own directory - passing an
# absolute manifest.mpd path from an unrelated caller cwd (e.g. this script invoked as a
# child process by a server whose cwd is its own source directory) silently writes
# chunk-stream*.m4s/init-stream*.m4s next to the caller instead of into dash/. Running
# from inside dash/ with a bare relative manifest name sidesteps the caller's cwd entirely.
Push-Location (Join-Path $out 'dash')
try {
    Invoke-Native $FfmpegPath ($common + @('-i',(Join-Path $out 'sample-720p.mp4'),'-map','0:v:0','-map','0:a:0','-c','copy','-f','dash','-seg_duration','2','-use_timeline','1','-use_template','1','manifest.mpd'))
}
finally {
    Pop-Location
}
@'
WEBVTT

00:00:00.000 --> 00:00:03.000
MediaTrace deterministic fixture.

00:00:03.000 --> 00:00:08.000
Generated locally; no copyrighted source media.
'@ | Set-Content -LiteralPath (Join-Path $out 'sample-en.vtt') -Encoding utf8NoBOM

$probeTargets = @('sample-360p.mp4','sample-720p.mp4','audio-en.m4a','audio-ko.m4a')
$probe = @{}
foreach ($name in $probeTargets) {
    $json = & $FfprobePath -v error -show_format -show_streams -of json (Join-Path $out $name)
    if ($LASTEXITCODE -ne 0) { throw "FFprobe failed for $name" }
    $probe[$name] = ($json -join "`n" | ConvertFrom-Json -Depth 100)
}

$files = Get-ChildItem -LiteralPath $out -File -Recurse | Where-Object Name -ne 'fixtures-manifest.json' | Sort-Object FullName | ForEach-Object {
    $hash = Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256
    [ordered]@{
        path = Get-RelativeUnixPath $out $_.FullName
        sizeBytes = $_.Length
        sha256 = $hash.Hash.ToLowerInvariant()
    }
}
$manifest = [ordered]@{
    schemaVersion = 1
    generator = 'scripts/generate-test-fixtures.ps1'
    durationSeconds = 8
    generatedFromSyntheticSourcesOnly = $true
    files = @($files)
    probe = $probe
}
$manifest | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath (Join-Path $out 'fixtures-manifest.json') -Encoding utf8NoBOM
Write-Host "Generated and verified fixtures in $out"
