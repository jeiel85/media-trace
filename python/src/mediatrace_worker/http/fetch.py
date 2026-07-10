from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from mediatrace_worker.security.network_policy import NetworkTargetPolicy

DEFAULT_ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "text/html",
        "application/xhtml+xml",
        "application/json",
        "text/json",
        "application/vnd.apple.mpegurl",
        "application/x-mpegurl",
        "audio/mpegurl",
        "audio/x-mpegurl",
        "application/dash+xml",
        "text/xml",
        "application/xml",
    }
)


class FetchRejected(ValueError):
    """Raised when a fetch is refused by policy, redirect, content-type or size bounds."""


@dataclass(frozen=True, slots=True)
class FetchResult:
    finalUrl: str
    statusCode: int
    contentType: str | None
    body: bytes
    redirectCount: int


async def bounded_fetch(
    client: httpx.AsyncClient,
    url: str,
    *,
    policy: NetworkTargetPolicy,
    max_bytes: int,
    max_redirects: int,
    allowed_content_types: frozenset[str] = DEFAULT_ALLOWED_CONTENT_TYPES,
) -> FetchResult:
    """Fetch a URL with policy-validated hops, a content-type allowlist and a byte cap.

    The client must be constructed with ``follow_redirects=False`` (see
    ``http.client_factory.create_http_client``): every redirect hop is
    revalidated against ``policy`` (and thus re-resolved/re-checked for
    private/loopback targets) before being followed, and the final-host is
    always the one actually returned to the caller for provenance/redaction.
    A parser never receives an unbounded read: the response body is streamed
    into a bounded buffer and the fetch is aborted the moment ``max_bytes``
    would be exceeded.
    """
    current_url = url
    redirect_count = 0
    while True:
        await policy.validate_url(current_url)
        async with client.stream("GET", current_url) as response:
            if response.is_redirect:
                if redirect_count >= max_redirects:
                    raise FetchRejected("too many redirects")
                location = response.headers.get("location")
                if not location:
                    raise FetchRejected("redirect response missing Location header")
                await response.aclose()
                current_url = urljoin(current_url, location)
                redirect_count += 1
                continue

            content_type_header = response.headers.get("content-type", "")
            content_type = content_type_header.split(";")[0].strip().lower() or None
            if allowed_content_types and content_type not in allowed_content_types:
                raise FetchRejected(f"disallowed content-type: {content_type!r}")

            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise FetchRejected(f"response exceeded {max_bytes}-byte limit")

            return FetchResult(
                finalUrl=current_url,
                statusCode=response.status_code,
                contentType=content_type,
                body=bytes(body),
                redirectCount=redirect_count,
            )
