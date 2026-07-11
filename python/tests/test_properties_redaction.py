from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from mediatrace_worker.security.redaction import (
    is_sensitive_key,
    redact_headers,
    redact_url,
    redact_value,
)

_REDACTED = "<redacted>"  # mirrors redaction.py's private module constant of the same name

# Substrings _SENSITIVE_KEY_RE actually matches (case-insensitively, as a substring
# anywhere in the key) - read from redaction.py rather than guessed.
_SENSITIVE_MARKERS = (
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "token",
    "jwt",
    "secret",
    "password",
    "passwd",
    "credential",
    "api-key",
    "access-key",
    "session",
    "signature",
    "signed",
    "policy",
    "private-key",
    "client-secret",
    "refresh-token",
    "expires",
)
_BENIGN_HEADER_NAMES = ("Accept", "Content-Type", "User-Agent", "X-Request-Id", "Range", "Host")

_NOISE = st.text(alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd")), max_size=12)


@st.composite
def _sensitive_header_name(draw: st.DrawFn) -> str:
    marker = draw(st.sampled_from(_SENSITIVE_MARKERS))
    marker = draw(st.sampled_from([marker, marker.upper(), marker.title()]))
    prefix = draw(_NOISE)
    suffix = draw(_NOISE)
    return f"{prefix}{marker}{suffix}"


@st.composite
def _header_pair(draw: st.DrawFn) -> tuple[str, str]:
    name = draw(st.one_of(_sensitive_header_name(), st.sampled_from(_BENIGN_HEADER_NAMES)))
    value = draw(st.text(max_size=40))
    return name, value


@given(pair=_header_pair())
@settings(max_examples=200)
def test_redact_headers_matches_is_sensitive_key_predicate(pair: tuple[str, str]) -> None:
    name, value = pair
    result = redact_headers({name: value})[name]
    if is_sensitive_key(name):
        assert result == _REDACTED
    else:
        assert result == value


_MARKER_VALUE = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd")), min_size=16, max_size=32
)
_QUERY_NAME = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu")), min_size=1, max_size=12
)


@given(pairs=st.lists(st.tuples(_QUERY_NAME, _MARKER_VALUE), min_size=1, max_size=6))
@settings(max_examples=150)
def test_redact_url_never_leaks_any_query_value(pairs: list[tuple[str, str]]) -> None:
    query = "&".join(f"{name}={value}" for name, value in pairs)
    url = f"https://cdn.example.com/video.m3u8?{query}"
    result = redact_url(url)
    for _name, value in pairs:
        assert value not in result
    assert "cdn.example.com" in result


# _OPAQUE_PATH_RE/_JWT_LIKE_PATH_RE only ever match the ASCII alphabet
# `[A-Za-z0-9_-]` (see redaction.py) - a broader Unicode alphabet (e.g. category "Ll"
# also includes non-ASCII lowercase letters like "\xb5") would generate segments the
# regexes never match, producing false failures unrelated to redact_url's behavior.
_ASCII_LETTERS_DIGITS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_OPAQUE_SEGMENT = st.text(alphabet=_ASCII_LETTERS_DIGITS, min_size=24, max_size=48)
_JWT_PART = st.text(alphabet=_ASCII_LETTERS_DIGITS + "_-", min_size=8, max_size=20)


@given(segment=_OPAQUE_SEGMENT)
@settings(max_examples=150)
def test_redact_url_never_leaks_opaque_path_segment(segment: str) -> None:
    url = f"https://cdn.example.com/stream/{segment}/master.m3u8"
    result = redact_url(url)
    assert segment not in result
    assert "master.m3u8" in result


@given(parts=st.tuples(_JWT_PART, _JWT_PART, _JWT_PART))
@settings(max_examples=150)
def test_redact_url_never_leaks_jwt_shaped_path_segment(parts: tuple[str, str, str]) -> None:
    jwt = ".".join(parts)
    url = f"https://cdn.example.com/hls/{jwt}/master.m3u8"
    result = redact_url(url)
    assert jwt not in result
    assert "master.m3u8" in result


@given(text=st.text(max_size=200))
@settings(max_examples=300)
def test_redact_url_never_raises_for_arbitrary_text(text: str) -> None:
    result = redact_url(text)
    assert isinstance(result, str)


@given(
    marker=st.sampled_from(_SENSITIVE_MARKERS),
    value=st.text(max_size=40),
    other_key=st.text(
        alphabet=st.characters(whitelist_categories=("Ll",)), min_size=1, max_size=10
    ),
    other_value=st.text(max_size=40),
)
@settings(max_examples=150)
def test_redact_value_never_leaks_sensitive_leaf_values(
    marker: str, value: str, other_key: str, other_value: str
) -> None:
    document = {marker: value, "nested": {marker: value}, other_key: other_value}
    result = redact_value(document)
    assert result[marker] == _REDACTED
    assert result["nested"][marker] == _REDACTED
    if not is_sensitive_key(other_key) and "://" not in other_value:
        assert result[other_key] == other_value


@given(depth=st.integers(min_value=0, max_value=40), text=st.text(max_size=10))
@settings(max_examples=50)
def test_redact_value_never_raises_for_arbitrarily_deep_nesting(depth: int, text: str) -> None:
    document: dict[str, object] = {"leaf": text}
    for _ in range(depth):
        document = {"child": document}
    result = redact_value(document)
    assert isinstance(result, dict)
