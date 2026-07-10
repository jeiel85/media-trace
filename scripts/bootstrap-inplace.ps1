[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion -lt [Version]'5.1') { throw 'PowerShell 5.1 or newer is required.' }
Set-StrictMode -Version Latest

$root = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
Push-Location $root
try {
    function Invoke-DotNet([string[]]$Arguments) {
        & dotnet @Arguments
        if ($LASTEXITCODE -ne 0) { throw "dotnet failed: $($Arguments -join ' ')" }
    }

    function New-ProductProject([string]$Template, [string]$Name, [string]$Output, [string]$Framework, [string]$ActualFramework) {
        # Template only accepts net10.0, we adjust csproj after creation for Windows TFMs
        $templateFramework = 'net10.0'
        Invoke-DotNet @('new', $Template, '-n', $Name, '-o', $Output, '-f', $templateFramework, '--no-restore')
        # If the actual framework has a Windows suffix, update the csproj
        if ($ActualFramework -ne 'net10.0') {
            $csproj = Join-Path $root "$Output/$Name.csproj"
            (Get-Content $csproj -Raw) -replace '<TargetFramework>net10.0</TargetFramework>', "<TargetFramework>$ActualFramework</TargetFramework>" | Set-Content $csproj -NoNewline -Encoding utf8NoBOM
        }
        $slnPath = Join-Path $root 'MediaTrace.slnx'
        Invoke-DotNet @('sln', $slnPath, 'add', "$Output/$Name.csproj")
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
        $slnPath = Join-Path $root 'MediaTrace.slnx'
        Invoke-DotNet @('sln', $slnPath, 'add', "$output/$Name.csproj")
    }

    function Add-ProjectReferences([string]$Project, [string[]]$References) {
        if (-not (Test-Path $Project)) { return }
        $existingRefs = & dotnet list $Project reference 2>$null | Select-String '\.csproj'
        $toAdd = @()
        foreach ($ref in $References) {
            $refName = [IO.Path]::GetFileName($ref)
            if (-not ($existingRefs -match [regex]::Escape($refName))) {
                $toAdd += $ref
            }
        }
        if ($toAdd.Count -gt 0) {
            Invoke-DotNet (@('add', $Project, 'reference') + $toAdd)
        }
    }

    # Move design docs to docs/design/ if not already there
    $designDir = Join-Path $root 'docs/design'
    if (-not (Test-Path (Join-Path $designDir '00-project-charter.md'))) {
        Write-Host 'Moving design documents to docs/design/...'
        New-Item -ItemType Directory -Force $designDir | Out-Null
        Get-ChildItem $root -File -Filter '*.md' | Copy-Item -Destination $designDir -Force
        foreach ($sub in @('adr','diagrams','backlog','contracts','database','config','templates')) {
            $src = Join-Path $root $sub
            if (Test-Path $src) {
                Copy-Item $src (Join-Path $designDir $sub) -Recurse -Force
            }
        }
        Copy-Item (Join-Path $root 'BUNDLE_MANIFEST.json') (Join-Path $designDir 'BUNDLE_MANIFEST.json') -Force
        Copy-Item (Join-Path $root 'DESIGN_VERSION.json') (Join-Path $designDir 'DESIGN_VERSION.json') -Force
        Copy-Item (Join-Path $root 'IMPLEMENTATION_STATUS.template.md') (Join-Path $designDir 'IMPLEMENTATION_STATUS.template.md') -Force
        # Remove design docs from root (keep only implementation files at root)
        Get-ChildItem $root -File -Filter '*.md' | Remove-Item -Force
        foreach ($sub in @('adr','diagrams','backlog','contracts','database','config','templates')) {
            $src = Join-Path $root $sub
            if (Test-Path $src) { Remove-Item $src -Recurse -Force }
        }
        Remove-Item (Join-Path $root 'BUNDLE_MANIFEST.json') -Force -ErrorAction SilentlyContinue
        Remove-Item (Join-Path $root 'DESIGN_VERSION.json') -Force -ErrorAction SilentlyContinue
        Remove-Item (Join-Path $root 'IMPLEMENTATION_STATUS.template.md') -Force -ErrorAction SilentlyContinue
    }

    # Create .NET solution
    if (-not (Test-Path 'MediaTrace.slnx')) {
        Invoke-DotNet @('new', 'sln', '-n', 'MediaTrace', '--format', 'slnx')
    }

    $projects = @(
        @{ Name = 'MediaTrace.App'; Template = 'wpf'; Framework = 'net10.0'; ActualFramework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Domain'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0' },
        @{ Name = 'MediaTrace.Application'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0' },
        @{ Name = 'MediaTrace.Contracts'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0' },
        @{ Name = 'MediaTrace.Persistence'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0' },
        @{ Name = 'MediaTrace.PythonBridge'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Downloads'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Security'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0-windows' },
        @{ Name = 'MediaTrace.Tooling'; Template = 'classlib'; Framework = 'net10.0'; ActualFramework = 'net10.0' }
    )

    # Create product projects
    foreach ($proj in $projects) {
        $csproj = Join-Path $root "src/$($proj.Name)/$($proj.Name).csproj"
        if (-not (Test-Path $csproj)) {
            Write-Host "Creating $($proj.Name)..."
            New-ProductProject $proj.Template $proj.Name "src/$($proj.Name)" $proj.Framework $proj.ActualFramework
        }
    }

    # Test projects
    $testProjectDefs = @(
        @{ Name = 'MediaTrace.Domain.Tests'; Framework = 'net10.0' }
        @{ Name = 'MediaTrace.Application.Tests'; Framework = 'net10.0' }
        @{ Name = 'MediaTrace.Contracts.Tests'; Framework = 'net10.0' }
        @{ Name = 'MediaTrace.Persistence.Tests'; Framework = 'net10.0' }
        @{ Name = 'MediaTrace.PythonBridge.Tests'; Framework = 'net10.0-windows' }
        @{ Name = 'MediaTrace.Downloads.Tests'; Framework = 'net10.0-windows' }
        @{ Name = 'MediaTrace.Security.Tests'; Framework = 'net10.0-windows' }
        @{ Name = 'MediaTrace.Tooling.Tests'; Framework = 'net10.0' }
        @{ Name = 'MediaTrace.Architecture.Tests'; Framework = 'net10.0' }
        @{ Name = 'MediaTrace.App.UiTests'; Framework = 'net10.0-windows' }
    )

    foreach ($tp in $testProjectDefs) {
        $csproj = Join-Path $root "tests/$($tp.Name)/$($tp.Name).csproj"
        if (-not (Test-Path $csproj)) {
            Write-Host "Creating $($tp.Name)..."
            New-TestProject $tp.Name $tp.Framework
        }
    }

    # Fixture server
    $fixtureProj = Join-Path $root 'tests/MediaTrace.FixtureServer/MediaTrace.FixtureServer.csproj'
    if (-not (Test-Path $fixtureProj)) {
        Write-Host 'Creating MediaTrace.FixtureServer...'
        New-ProductProject 'web' 'MediaTrace.FixtureServer' 'tests/MediaTrace.FixtureServer' 'net10.0' 'net10.0'
    }

    $src = 'src'

    # Add project references
    Write-Host 'Adding project references...'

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
        $testCsproj = "tests/MediaTrace.$name.Tests/MediaTrace.$name.Tests.csproj"
        $prodCsproj = "$src/MediaTrace.$name/MediaTrace.$name.csproj"
        if (Test-Path $testCsproj -and (Test-Path $prodCsproj)) {
            Add-ProjectReferences $testCsproj @($prodCsproj)
        }
    }

    Add-ProjectReferences 'tests/MediaTrace.Architecture.Tests/MediaTrace.Architecture.Tests.csproj' @(
        $projects | ForEach-Object { "$src/$($_.Name)/$($_.Name).csproj" }
    )

    Add-ProjectReferences 'tests/MediaTrace.App.UiTests/MediaTrace.App.UiTests.csproj' @(
        "$src/MediaTrace.App/MediaTrace.App.csproj"
    )

    # Create needed directories
    foreach ($dir in @('build', 'artifacts', 'fixtures/generated', 'licenses', 'manifests')) {
        New-Item -ItemType Directory -Force $dir | Out-Null
    }

    Write-Host "========================================"
    Write-Host "Repository bootstrap complete: $root"
    Write-Host "Next: dotnet restore --force-evaluate"
    Write-Host "========================================"
}
finally {
    Pop-Location
}
