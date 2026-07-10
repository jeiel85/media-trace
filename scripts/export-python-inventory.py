from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
import platform
from pathlib import Path
from typing import Any

from mediatrace_worker.core.inventory import RUNTIME_PACKAGES


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def first_metadata_value(distribution: metadata.Distribution, *names: str) -> str | None:
    for name in names:
        value = distribution.metadata.get(name)
        if value:
            return str(value)
    return None


def package_record(package_name: str) -> dict[str, Any]:
    try:
        distribution = metadata.distribution(package_name)
    except metadata.PackageNotFoundError:
        return {"name": package_name, "status": "missing"}

    canonical_name = first_metadata_value(distribution, "Name") or package_name
    return {
        "name": canonical_name,
        "version": distribution.version,
        "status": "installed",
        "license": first_metadata_value(distribution, "License-Expression", "License")
        or "NOASSERTION",
        "projectUrl": first_metadata_value(distribution, "Home-page"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    args = parser.parse_args()

    lock = args.lock.resolve(strict=True)
    spec = args.spec.resolve(strict=True)
    packages = [package_record(name) for name in sorted(RUNTIME_PACKAGES, key=str.casefold)]
    canonical = json.dumps(
        packages,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    document = {
        "schemaVersion": 1,
        "pythonVersion": platform.python_version(),
        "runtimePackageInventorySha256": hashlib.sha256(canonical).hexdigest(),
        "inputs": {
            "uvLock": {"path": lock.name, "sha256": sha256_file(lock)},
            "pyInstallerSpec": {"path": spec.name, "sha256": sha256_file(spec)},
        },
        "packages": packages,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
