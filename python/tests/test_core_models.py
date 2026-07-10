from __future__ import annotations

import pytest
from pydantic import ValidationError

from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.protocol.errors import WorkerRpcError


def test_worker_limits_defaults_and_validation() -> None:
    limits = WorkerLimits()
    assert limits.maxFrameBytes == 8 * 1024 * 1024
    assert limits.maxRedirects == 10
    with pytest.raises(ValidationError):
        WorkerLimits(maxCandidates=0)
    with pytest.raises(ValidationError):
        WorkerLimits(extraValue=1)  # type: ignore[call-arg]


def test_worker_rpc_error_payload() -> None:
    assert WorkerRpcError("RPC-1", "safe").to_payload() == {
        "code": "RPC-1",
        "message": "safe",
    }
    assert WorkerRpcError("RPC-2", "safe", {"count": 1}).to_payload()["detail"] == {"count": 1}


@pytest.mark.asyncio
async def test_http_client_is_explicit_and_bounded() -> None:
    with pytest.raises(ValueError):
        create_http_client(timeout_seconds=0)
    async with create_http_client(timeout_seconds=2, max_connections=3) as client:
        assert client.follow_redirects is False
        assert client.headers["User-Agent"] == "MediaTrace/0.1"
