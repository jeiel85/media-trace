"""Regenerates BUNDLE_MANIFEST.json from the current bundle file set.

The bundle file set is git-tracked files plus untracked-but-not-gitignored files
(see ``bundle_files()`` in validate-design-bundle.py for why this - not a raw
filesystem walk - is the correct definition). Run this after any change to the
repository's file set, then re-run validate-design-bundle.py to confirm a clean
pass.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def bundle_relative_paths() -> list[str]:
    output = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    return sorted(
        relative for relative in output.splitlines() if relative != "BUNDLE_MANIFEST.json"
    )


def main() -> None:
    design_version = json.loads((ROOT / "DESIGN_VERSION.json").read_text(encoding="utf-8"))
    files = []
    for relative in bundle_relative_paths():
        path = ROOT / relative
        data = path.read_bytes()
        files.append(
            {
                "path": relative,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    manifest = {
        "schemaVersion": "1.0",
        "designRevision": design_version["designRevision"],
        "securityProfile": design_version["securityProfile"],
        "generatedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "files": files,
    }
    manifest_path = ROOT / "BUNDLE_MANIFEST.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Wrote {manifest_path} with {len(files)} files.")


if __name__ == "__main__":
    main()
