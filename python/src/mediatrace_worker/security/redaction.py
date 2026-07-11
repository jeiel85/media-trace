from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import SplitResult, quote, unquote_plus, urlsplit, urlunsplit

_REDACTED = "<redacted>"
_SENSITIVE_KEY_RE = re.compile(
    r"(?i)(authorization|proxy[-_]?authorization|cookie|set[-_]?cookie|token|jwt|secret|password|passwd|credential|api[-_]?key|access[-_]?key|session|signature|signed|policy|private[-_]?key|client[-_]?secret|refresh[-_]?token|expires)"
)
_OPAQUE_PATH_RE = re.compile(r"^(?:[A-Za-z0-9_-]{24,}|[A-Fa-f0-9]{20,})$")
# A JWT-shaped path segment (header.payload.signature, each part base64url) is exactly
# as sensitive as an opaque token but _OPAQUE_PATH_RE's character class excludes '.', so
# it never matched - discovered via an adversarial diagnostic-export audit (GOAL 10):
# a JWT embedded in a URL path (no query string) passed through redact_url() completely
# unredacted. Each segment must be non-trivial length to avoid matching short dotted
# strings like version numbers or file extensions.
_JWT_LIKE_PATH_RE = re.compile(r"^[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}$")
_MAX_DEPTH = 12
_SAFE_QUERY_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_MAX_ITEMS = 1_000


def is_sensitive_key(name: str) -> bool:
    return bool(_SENSITIVE_KEY_RE.search(name))


def redact_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {name: _REDACTED if is_sensitive_key(name) else value for name, value in headers.items()}


def _safe_netloc(parts: SplitResult) -> str:
    host = parts.hostname
    if host is None:
        return ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"{host}:{parts.port}" if parts.port is not None else host


def redact_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        netloc = _safe_netloc(parts)
    except (ValueError, UnicodeError):
        return "<invalid-url>"
    segments: list[str] = []
    for segment in parts.path.split("/"):
        decoded = segment
        if (
            _OPAQUE_PATH_RE.fullmatch(decoded)
            or _JWT_LIKE_PATH_RE.fullmatch(decoded)
            or is_sensitive_key(decoded)
        ):
            segments.append(quote(_REDACTED, safe=""))
        else:
            segments.append(segment[:200])
    query_parts: list[str] = []
    for index, name_value in enumerate(item for item in parts.query.split("&") if item):
        if "=" not in name_value:
            safe_name = f"param{index + 1}"
        else:
            raw_name = unquote_plus(name_value.split("=", 1)[0])
            safe_name = raw_name if _SAFE_QUERY_NAME_RE.fullmatch(raw_name) else f"param{index + 1}"
        query_parts.append(f"{quote(safe_name, safe='')}={quote(_REDACTED, safe='')}")
    query = "&".join(query_parts)
    return urlunsplit((parts.scheme.lower(), netloc, "/".join(segments), query, ""))


def redact_value(value: Any, *, _depth: int = 0) -> Any:
    if _depth > _MAX_DEPTH:
        return "<truncated-depth>"
    if isinstance(value, str):
        return redact_url(value) if "://" in value else value[:65_536]
    if isinstance(value, Mapping):
        output: dict[str, Any] = {}
        mapping = cast(Mapping[object, object], value)
        for index, (key, item) in enumerate(mapping.items()):
            if index >= _MAX_ITEMS:
                output["<truncated>"] = True
                break
            key_text = str(key)[:256]
            output[key_text] = (
                _REDACTED if is_sensitive_key(key_text) else redact_value(item, _depth=_depth + 1)
            )
        return output
    if isinstance(value, (list, tuple)):
        items = cast(list[object] | tuple[object, ...], value)
        redacted: list[Any] = [redact_value(item, _depth=_depth + 1) for item in items[:_MAX_ITEMS]]
        if len(items) > _MAX_ITEMS:
            redacted.append("<truncated>")
        return redacted if isinstance(value, list) else tuple(redacted)
    return value
