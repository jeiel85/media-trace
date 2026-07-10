[CmdletBinding()]
param([Parameter(Mandatory = $true)][string]$Destination)

$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion -lt [Version]'7.4') { throw 'PowerShell 7.4 or newer is required.' }
Set-StrictMode -Version Latest

$bundleRoot = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$destinationPath = [IO.Path]::GetFullPath($Destination)

if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    throw '.NET SDK was not found.'
}
if ($destinationPath.StartsWith($bundleRoot, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Destination must not be inside the design bundle.'
}
if (Test-Path $destinationPath) {
    if ((Get-ChildItem $destinationPath -Force | Measure-Object).Count -ne 0) {
        throw "Destination must be empty: $destinationPath"
    }
}
else {
    New-Item -ItemType Directory -Path $destinationPath | Out-Null
}

foreach ($file in @(
    'global.json',
    'Directory.Build.props',
    'Directory.Packages.props',
    'NuGet.config',
    '.editorconfig',
    '.gitignore'
)) {
    Copy-Item (Join-Path $bundleRoot $file) $destinationPath
}
Copy-Item (Join-Path $bundleRoot 'IMPLEMENTATION_STATUS.template.md') (Join-Path $destinationPath 'IMPLEMENTATION_STATUS.md')

foreach ($directory in @('python', 'contracts', 'database', 'config', 'scripts', 'templates')) {
    Copy-Item (Join-Path $bundleRoot $directory) (Join-Path $destinationPath $directory) -Recurse -Force
}

$designDestination = Join-Path $destinationPath 'docs/design'
New-Item -ItemType Directory -Force $designDestination | Out-Null
Get-ChildItem $bundleRoot -File -Filter '*.md' | Copy-Item -Destination $designDestination
foreach ($directory in @('adr','diagrams')) { Copy-Item (Join-Path $bundleRoot $directory) (Join-Path $designDestination $directory) -Recurse -Force }
Copy-Item (Join-Path $bundleRoot 'DESIGN_VERSION.json') $designDestination

function Invoke-DotNet([string[]]$Arguments) {
    & dotnet @Arguments
    if ($LASTEXITCODE -ne 0) { throw "dotnet failed: $($Arguments -join ' ')" }
}

function New-ProductProject([string]$Template, [string]$Name, [string]$Output, [string]$Framework) {
    Invoke-DotNet @('new', $Template, '-n', $Name, '-o', $Output, '-f', $Framework, '--no-restore')
    Invoke-DotNet @('sln', 'MediaTrace.slnx', 'add', "$Output/$Name.csproj")
}

function New-TestProject([string]$Name, [string]$Framework) {
    $output = "tests/$Name"
    New-Item -ItemType Directory -Force $output | Out-Null
    @"
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>$Framework</TargetFramework>
    <IsTestProject>true</IsTestProject>
    <IsPackable>false</IsPackable>
  </PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Microsoft.NET.Test.Sdk" />
    <PackageReference Include="MSTest" />
  </ItemGroup>
</Project>
"@ | Set-Content "$output/$Name.csproj" -Encoding utf8NoBOM
    @"
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace $($Name.Replace('.', '_'));

[TestClass]
public sealed class BootstrapSmokeTests
{
    [TestMethod]
    public void ProjectLoads() => Assert.IsTrue(true);
}
"@ | Set-Content "$output/BootstrapSmokeTests.cs" -Encoding utf8NoBOM
    Invoke-DotNet @('sln', 'MediaTrace.slnx', 'add', "$output/$Name.csproj")
}

function Add-ProjectReferences([string]$Project, [string[]]$References) {
    Invoke-DotNet (@('add', $Project, 'reference') + $References)
}

Push-Location $destinationPath
try {
    Invoke-DotNet @('new', 'sln', '-n', 'MediaTrace', '--format', 'slnx')

    $projects = @(
        @{ Name = 'MediaTrace.App'; Template = 'wpf'; Framework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Domain'; Template = 'classlib'; Framework = 'net10.0' },
        @{ Name = 'MediaTrace.Application'; Template = 'classlib'; Framework = 'net10.0' },
        @{ Name = 'MediaTrace.Contracts'; Template = 'classlib'; Framework = 'net10.0' },
        @{ Name = 'MediaTrace.Persistence'; Template = 'classlib'; Framework = 'net10.0' },
        @{ Name = 'MediaTrace.PythonBridge'; Template = 'classlib'; Framework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Downloads'; Template = 'classlib'; Framework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Security'; Template = 'classlib'; Framework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Tooling'; Template = 'classlib'; Framework = 'net10.0' }
    )
    foreach ($project in $projects) {
        New-ProductProject $project.Template $project.Name "src/$($project.Name)" $project.Framework
    }

    foreach ($name in @('Domain', 'Application', 'Contracts', 'Persistence', 'PythonBridge', 'Downloads', 'Security', 'Tooling')) {
        $framework = if ($name -in @('Security','PythonBridge','Downloads')) { 'net10.0-windows' } else { 'net10.0' }
        New-TestProject "MediaTrace.$name.Tests" $framework
    }
    New-TestProject 'MediaTrace.Architecture.Tests' 'net10.0'
    New-TestProject 'MediaTrace.App.UiTests' 'net10.0-windows'
    New-ProductProject 'web' 'MediaTrace.FixtureServer' 'tests/MediaTrace.FixtureServer' 'net10.0'

    $src = 'src'
    Add-ProjectReferences "$src/MediaTrace.Contracts/MediaTrace.Contracts.csproj" @(
        "$src/MediaTrace.Domain/MediaTrace.Domain.csproj"
    )
    Add-ProjectReferences "$src/MediaTrace.Application/MediaTrace.Application.csproj" @(
        "$src/MediaTrace.Domain/MediaTrace.Domain.csproj",
        "$src/MediaTrace.Contracts/MediaTrace.Contracts.csproj"
    )
    foreach ($name in @('Persistence', 'Security', 'Tooling')) {
        Add-ProjectReferences "$src/MediaTrace.$name/MediaTrace.$name.csproj" @(
            "$src/MediaTrace.Application/MediaTrace.Application.csproj",
            "$src/MediaTrace.Domain/MediaTrace.Domain.csproj",
            "$src/MediaTrace.Contracts/MediaTrace.Contracts.csproj"
        )
    }
    Add-ProjectReferences "$src/MediaTrace.PythonBridge/MediaTrace.PythonBridge.csproj" @(
        "$src/MediaTrace.Application/MediaTrace.Application.csproj",
        "$src/MediaTrace.Domain/MediaTrace.Domain.csproj",
        "$src/MediaTrace.Contracts/MediaTrace.Contracts.csproj",
        "$src/MediaTrace.Tooling/MediaTrace.Tooling.csproj",
        "$src/MediaTrace.Security/MediaTrace.Security.csproj"
    )
    Add-ProjectReferences "$src/MediaTrace.Downloads/MediaTrace.Downloads.csproj" @(
        "$src/MediaTrace.Application/MediaTrace.Application.csproj",
        "$src/MediaTrace.Domain/MediaTrace.Domain.csproj",
        "$src/MediaTrace.Contracts/MediaTrace.Contracts.csproj",
        "$src/MediaTrace.PythonBridge/MediaTrace.PythonBridge.csproj",
        "$src/MediaTrace.Tooling/MediaTrace.Tooling.csproj",
        "$src/MediaTrace.Security/MediaTrace.Security.csproj"
    )

    $implementationProjects = $projects |
        Where-Object Name -ne 'MediaTrace.App' |
        ForEach-Object { "$src/$($_.Name)/$($_.Name).csproj" }
    Add-ProjectReferences "$src/MediaTrace.App/MediaTrace.App.csproj" @($implementationProjects)

    foreach ($name in @('Domain', 'Application', 'Contracts', 'Persistence', 'PythonBridge', 'Downloads', 'Security', 'Tooling')) {
        Add-ProjectReferences "tests/MediaTrace.$name.Tests/MediaTrace.$name.Tests.csproj" @(
            "$src/MediaTrace.$name/MediaTrace.$name.csproj"
        )
    }
    Add-ProjectReferences 'tests/MediaTrace.App.UiTests/MediaTrace.App.UiTests.csproj' @(
        "$src/MediaTrace.App/MediaTrace.App.csproj"
    )
    Add-ProjectReferences 'tests/MediaTrace.Architecture.Tests/MediaTrace.Architecture.Tests.csproj' @(
        $projects | ForEach-Object { "$src/$($_.Name)/$($_.Name).csproj" }
    )

    New-Item -ItemType Directory -Force 'build', 'artifacts', 'fixtures/generated', 'licenses', 'manifests' | Out-Null
    Write-Host "Repository shell created: $destinationPath"
    Write-Host 'No network restore was performed. Next: review and create NuGet/uv locks.'
}
finally {
    Pop-Location
}
