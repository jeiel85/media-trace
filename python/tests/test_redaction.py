from __future__ import annotations

from mediatrace_worker.security.redaction import redact_headers, redact_url, redact_value


def test_redacts_common_sensitive_headers_and_keys() -> None:
    headers = redact_headers(
        {"Authorization": "Bearer secret", "X-Api-Key": "SECRET", "Accept": "video/*"}
    )
    assert (
        headers["Authorization"] == "<redacted>"
        and headers["X-Api-Key"] == "<redacted>"
        and headers["Accept"] == "video/*"
    )
    value = redact_value(
        {"access_token": "SECRET", "password": "PW", "nested": {"client_secret": "S"}}
    )
    assert "SECRET" not in repr(value) and "PW" not in repr(value)


def test_redacts_all_query_values_userinfo_fragment_and_opaque_path() -> None:
    value = redact_url(
        "https://user:pass@cdn.example/a/abcdefghijklmnopqrstuvwxyz012345/video.m3u8?quality=hd&jwt=ABC#private"
    )
    for secret in (
        "user",
        "pass",
        "abcdefghijklmnopqrstuvwxyz012345",
        "quality=hd",
        "ABC",
        "private",
    ):
        assert secret not in value
    assert "quality=%3Credacted%3E" in value


def test_bare_query_token_is_not_preserved_as_a_parameter_name() -> None:
    secret = "eyJhbGciOiJIUzI1NiJ9." + "very-secret-token"
    value = redact_url(f"https://cdn.example/video?{secret}")
    assert secret not in value
    assert "param1=%3Credacted%3E" in value


def test_jwt_shaped_path_segment_is_redacted_even_without_a_query_string() -> None:
    # Regression: _OPAQUE_PATH_RE's character class excluded '.', so a JWT
    # (header.payload.signature, dot-separated) placed directly in the URL path -
    # common for signed CDN/stream URLs - passed through completely unredacted.
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLTEyMyJ9.SGVsbG9Xb3JsZFNpZ25hdHVyZQ"
    value = redact_url(f"https://stream.cdn.example/hls/{jwt}/master.m3u8")
    assert jwt not in value
    assert "master.m3u8" in value
