from __future__ import annotations

import httpx


def create_http_client(*, timeout_seconds: float, max_connections: int = 20) -> httpx.AsyncClient:
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    return httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=httpx.Timeout(timeout_seconds),
        limits=httpx.Limits(
            max_connections=max_connections, max_keepalive_connections=min(10, max_connections)
        ),
        headers={"User-Agent": "MediaTrace/0.1"},
    )
