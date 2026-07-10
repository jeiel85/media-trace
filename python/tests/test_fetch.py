from __future__ import annotations

import httpx
import pytest
import respx

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.http.fetch import FetchRejected, bounded_fetch
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _policy(*hosts: str) -> NetworkTargetPolicy:
    return NetworkTargetPolicy(approved_hosts=frozenset(hosts))


@pytest.mark.asyncio
async def test_bounded_fetch_happy_path() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/index.html").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "text/html"}, content=b"<html></html>"
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            result = await bounded_fetch(
                client,
                "https://media.example/index.html",
                policy=_policy("media.example"),
                max_bytes=1024,
                max_redirects=3,
            )
    assert result.statusCode == 200
    assert result.contentType == "text/html"
    assert result.body == b"<html></html>"
    assert result.redirectCount == 0
    assert result.finalUrl == "https://media.example/index.html"


@pytest.mark.asyncio
async def test_bounded_fetch_follows_validated_redirect_and_resolves_relative_location() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/start").mock(
            return_value=httpx.Response(302, headers={"location": "/final"})
        )
        router.get("https://media.example/final").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "application/json"}, content=b"{}"
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            result = await bounded_fetch(
                client,
                "https://media.example/start",
                policy=_policy("media.example"),
                max_bytes=1024,
                max_redirects=3,
            )
    assert result.redirectCount == 1
    assert result.finalUrl == "https://media.example/final"
    assert result.body == b"{}"


@pytest.mark.asyncio
async def test_bounded_fetch_revalidates_policy_on_cross_host_redirect() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/start").mock(
            return_value=httpx.Response(
                302, headers={"location": "https://untrusted.example/final"}
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            with pytest.raises(NetworkTargetRejected):
                await bounded_fetch(
                    client,
                    "https://media.example/start",
                    policy=_policy("media.example"),
                    max_bytes=1024,
                    max_redirects=3,
                )


@pytest.mark.asyncio
async def test_bounded_fetch_rejects_too_many_redirects() -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get("https://media.example/hop0").mock(
            return_value=httpx.Response(302, headers={"location": "/hop1"})
        )
        router.get("https://media.example/hop1").mock(
            return_value=httpx.Response(302, headers={"location": "/hop2"})
        )
        async with create_http_client(timeout_seconds=5) as client:
            with pytest.raises(FetchRejected, match="too many redirects"):
                await bounded_fetch(
                    client,
                    "https://media.example/hop0",
                    policy=_policy("media.example"),
                    max_bytes=1024,
                    max_redirects=1,
                )


@pytest.mark.asyncio
async def test_bounded_fetch_rejects_disallowed_content_type() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/exe").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "application/octet-stream"}, content=b"binary"
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            with pytest.raises(FetchRejected, match="content-type"):
                await bounded_fetch(
                    client,
                    "https://media.example/exe",
                    policy=_policy("media.example"),
                    max_bytes=1024,
                    max_redirects=3,
                )


@pytest.mark.asyncio
async def test_bounded_fetch_rejects_oversized_body() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/big").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "text/html"}, content=b"x" * 2048
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            with pytest.raises(FetchRejected, match="byte limit"):
                await bounded_fetch(
                    client,
                    "https://media.example/big",
                    policy=_policy("media.example"),
                    max_bytes=1024,
                    max_redirects=3,
                )


@pytest.mark.asyncio
async def test_bounded_fetch_rejects_unapproved_host_before_any_request() -> None:
    with respx.mock(assert_all_called=False):
        async with create_http_client(timeout_seconds=5) as client:
            with pytest.raises(NetworkTargetRejected):
                await bounded_fetch(
                    client,
                    "https://untrusted.example/index.html",
                    policy=_policy("media.example"),
                    max_bytes=1024,
                    max_redirects=3,
                )
