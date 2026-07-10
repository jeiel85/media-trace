from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from importlib import metadata

RUNTIME_PACKAGES = (
    "yt-dlp",
    "streamlink",
    "playwright",
    "m3u8",
    "pydantic",
    "pydantic-settings",
    "httpx",
    "truststore",
    "selectolax",
    "lxml",
    "defusedxml",
    "isodate",
    "jmespath",
    "rapidfuzz",
    "tenacity",
    "structlog",
    "platformdirs",
    "psutil",
    "orjson",
    "ijson",
    "aiofiles",
)


def installed_versions(package_names: Iterable[str] = RUNTIME_PACKAGES) -> dict[str, str]:
    result: dict[str, str] = {}
    for package_name in sorted(set(package_names), key=str.casefold):
        try:
            result[package_name] = metadata.version(package_name)
        except metadata.PackageNotFoundError:
            result[package_name] = "missing"
    return result


def inventory_sha256(inventory: dict[str, str]) -> str:
    canonical = json.dumps(
        inventory,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
