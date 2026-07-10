# 32. Open-Source Compliance and SBOM

## Required release artifacts

- `sbom-dotnet.cdx.json`
- `sbom-python.cdx.json`
- `sbom-binaries.cdx.json`
- `THIRD_PARTY_NOTICES.txt`
- `licenses/` directory containing required texts
- `dependency-inventory.json`
- vulnerability audit reports

## Inventory fields

Name, version, ecosystem, source URL, artifact SHA-256, license expression, transitive/direct, runtime/build/test role, redistribution status, notice path and replacement owner.

## Gates

1. No runtime dependency with unknown source.
2. No unreviewed copyleft impact in the selected distribution mode.
3. FFmpeg build configuration is explicitly classified as LGPL or GPL according to actual options.
4. Chromium notices are included.
5. PyInstaller bootloader obligations are recorded.
6. Vulnerability waivers include CVE, impact, compensating control, owner and expiry.

Private source code does not remove obligations attached to redistributed binaries. The design keeps compliance artifacts even for personal use so later distribution does not require reconstructing history.

## Private-source interpretation

MediaTrace application source remains private. Public-source release procedures, signed public provenance and vulnerability intake are deferred. Internal dependency inventory, exact versions, licenses, source locations, hashes, notices and SBOM generation remain mandatory because binaries may be distributed later and supply-chain risk exists regardless of repository visibility.
