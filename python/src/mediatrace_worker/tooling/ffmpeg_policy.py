from __future__ import annotations

import shutil
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlsplit

_ALLOWED_REMOTE_PROTOCOLS = frozenset({"http", "https", "tcp", "tls"})
_FORBIDDEN_PROTOCOLS = frozenset(
    {"concat", "concatf", "subfile", "pipe", "data", "smb", "ssh", "ftp", "crypto"}
)


def validate_manifest_reference(reference: str, *, allow_local_file: bool = False) -> str:
    scheme = urlsplit(reference).scheme.casefold()
    # A scheme-less reference ("//host/path", a bare relative path, ...) must never
    # silently pass through: both checks below are guarded on `scheme` being truthy,
    # so without this explicit rejection an empty scheme would skip the forbidden- and
    # unsupported-protocol checks entirely rather than being validated against them.
    if not scheme:
        raise ValueError("manifest reference must include an explicit protocol scheme")
    if scheme in _FORBIDDEN_PROTOCOLS:
        raise ValueError(f"forbidden media protocol: {scheme}")
    if scheme == "file" and not allow_local_file:
        raise ValueError("remote manifests may not reference local files")
    if scheme not in _ALLOWED_REMOTE_PROTOCOLS and not (allow_local_file and scheme == "file"):
        raise ValueError(f"unsupported media protocol: {scheme}")
    return scheme


def build_protocol_whitelist(
    protocols: Iterable[str], *, include_host_local_file: bool = False
) -> str:
    normalized = {item.casefold() for item in protocols}
    if not normalized <= _ALLOWED_REMOTE_PROTOCOLS:
        raise ValueError("execution plan requested a non-allowlisted protocol")
    if include_host_local_file:
        normalized.add("file")
    return ",".join(sorted(normalized))


def locate_tool(name: str) -> Path:
    """Resolve the ``ffmpeg``/``ffprobe`` executable via a PATH lookup.

    v1 placeholder pending the toolchain-lock, hash-verified binary resolution
    a later packaging goal will add (ADR 0009; docs/design/13-packaging-and-toolchain.md)
    - this intentionally does not verify hash/version/source.
    """
    # Imported locally to avoid a module-level dependency from the tooling package
    # (shared by every engine) onto the downloaders package's contract types.
    from mediatrace_worker.downloaders.base import DownloadEngineError

    resolved = shutil.which(name)
    if resolved is None:
        raise DownloadEngineError("TOOL-001", f"required external tool not found on PATH: {name}")
    return Path(resolved)
