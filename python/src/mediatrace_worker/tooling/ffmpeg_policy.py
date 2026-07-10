from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import urlsplit

_ALLOWED_REMOTE_PROTOCOLS = frozenset({"http", "https", "tcp", "tls"})
_FORBIDDEN_PROTOCOLS = frozenset(
    {"concat", "concatf", "subfile", "pipe", "data", "smb", "ssh", "ftp", "crypto"}
)


def validate_manifest_reference(reference: str, *, allow_local_file: bool = False) -> str:
    scheme = urlsplit(reference).scheme.casefold()
    if scheme in _FORBIDDEN_PROTOCOLS:
        raise ValueError(f"forbidden media protocol: {scheme}")
    if scheme == "file" and not allow_local_file:
        raise ValueError("remote manifests may not reference local files")
    if (
        scheme
        and scheme not in _ALLOWED_REMOTE_PROTOCOLS
        and not (allow_local_file and scheme == "file")
    ):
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
