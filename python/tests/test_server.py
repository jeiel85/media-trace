from __future__ import annotations

import json
from io import BytesIO
from typing import Any

import pytest

from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.server import ProtocolServer


def _frame(value: dict[str, object]) -> bytes:
    payload = json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload


def _request(
    request_id: str,
    method: str,
    *,
    protocol: str = "1.0",
    params: dict[str, object] | None = None,
) -> dict[str, object]:
    return {
        "protocol": protocol,
        "kind": "request",
        "id": request_id,
        "method": method,
        "params": params or {},
    }


def _initialize(request_id: str = "init") -> dict[str, object]:
    return _request(
        request_id,
        "worker.initialize",
        params={
            "supportedProtocolMin": "1.0",
            "supportedProtocolMax": "1.0",
            "hostVersion": "test-host",
            "locale": "ko-KR",
        },
    )


async def _run_server(messages: list[dict[str, object]]) -> list[dict[str, Any]]:
    source = BytesIO(b"".join(_frame(message) for message in messages))
    target = BytesIO()
    await ProtocolServer(reader=FrameReader(source), writer=FrameWriter(target)).run()
    target.seek(0)
    reader = FrameReader(target)
    responses: list[dict[str, Any]] = []
    while (response := await reader.read()) is not None:
        responses.append(response)
    return responses


def _by_id(responses: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): item for item in responses}


@pytest.mark.asyncio
async def test_server_initialize_health_self_test_and_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("YTDLP_NO_PLUGINS", "1")
    responses = await _run_server(
        [
            _initialize(),
            _request("health", "worker.health"),
            _request("self", "worker.selfTest"),
            _request("stop", "worker.shutdown"),
        ]
    )
    by_id = _by_id(responses)
    assert by_id["init"]["result"]["selectedProtocol"] == "1.0"
    assert by_id["init"]["result"]["schemaVersion"] == 2
    assert "capabilities" in by_id["init"]["result"]
    assert by_id["health"]["result"]["status"] == "ready"
    assert by_id["self"]["result"]["ytDlpExternalPluginsDisabled"] is True
    assert by_id["stop"]["result"] == {"accepted": True}


@pytest.mark.asyncio
async def test_server_rejects_request_before_initialize_but_allows_shutdown() -> None:
    responses = await _run_server(
        [_request("early", "worker.selfTest"), _request("stop", "worker.shutdown")]
    )
    by_id = _by_id(responses)
    assert by_id["early"]["error"]["code"] == "RPC-428"
    assert by_id["stop"]["result"] == {"accepted": True}


@pytest.mark.asyncio
async def test_server_rejects_duplicate_request_id() -> None:
    responses = await _run_server(
        [
            _initialize(),
            _request("same", "worker.health"),
            _request("same", "worker.health"),
            _request("stop", "worker.shutdown"),
        ]
    )
    duplicate_responses = [item for item in responses if item.get("id") == "same"]
    assert duplicate_responses[0]["result"]["status"] == "ready"
    assert duplicate_responses[1]["error"]["code"] == "RPC-409"


@pytest.mark.asyncio
async def test_server_rejects_protocol_change_after_initialize() -> None:
    responses = await _run_server(
        [
            _initialize(),
            _request("wrong", "worker.health", protocol="1.1"),
            _request("stop", "worker.shutdown"),
        ]
    )
    assert _by_id(responses)["wrong"]["error"]["code"] == "RPC-409"


@pytest.mark.asyncio
async def test_server_rejects_wrong_direction_and_unknown_method() -> None:
    responses = await _run_server(
        [
            _initialize(),
            {
                "protocol": "1.0",
                "kind": "response",
                "id": "wrong-direction",
                "result": {},
            },
            _request("unknown", "worker.notImplemented"),
            _request("stop", "worker.shutdown"),
        ]
    )
    by_id = _by_id(responses)
    assert by_id["wrong-direction"]["error"]["code"] == "RPC-400"
    assert by_id["unknown"]["error"]["code"] == "RPC-404"


@pytest.mark.asyncio
async def test_server_rejects_incompatible_initialize_range() -> None:
    incompatible = _request(
        "init",
        "worker.initialize",
        params={
            "supportedProtocolMin": "1.1",
            "supportedProtocolMax": "1.2",
            "hostVersion": "test-host",
            "locale": "ko-KR",
        },
    )
    responses = await _run_server([incompatible, _request("stop", "worker.shutdown")])
    assert _by_id(responses)["init"]["error"]["code"] == "RPC-409"


@pytest.mark.asyncio
async def test_server_mandatory_methods_are_recognized() -> None:
    # analysis.start (GOAL 7, analyzers/orchestrator.py) and browser.open/rescan/close
    # (GOAL 8, analyzers/browser.py) are all implemented now; each is exercised with
    # well-formed params and a fake orchestrator/analyzer in test_server_analysis.py
    # and test_server_browser.py respectively. Sending malformed/empty params here
    # (missing required fields) still proves each method is *recognized* and routed to
    # real validation (RPC-400), not the blanket "unimplemented" RPC-501 that
    # download.start (still unimplemented) returns.
    responses = await _run_server(
        [
            _initialize(),
            _request("diag", "diagnostics.snapshot"),
            _request("start", "analysis.start", params={"url": "https://example.com"}),
            _request("bopen", "browser.open"),
            _request("brescan", "browser.rescan"),
            _request("bclose", "browser.close"),
            _request("dl", "download.start"),
            _request("stop", "worker.shutdown"),
        ]
    )
    by_id = _by_id(responses)
    assert by_id["diag"]["result"]["workerVersion"] is not None
    for key in ("start", "bopen", "brescan", "bclose"):
        assert by_id[key]["error"]["code"] == "RPC-400"
    assert by_id["dl"]["error"]["code"] == "RPC-501"


@pytest.mark.asyncio
async def test_server_diagnostics_snapshot_matches_handshake() -> None:
    responses = await _run_server(
        [
            _initialize(),
            _request("diag", "diagnostics.snapshot"),
            _request("stop", "worker.shutdown"),
        ]
    )
    by_id = _by_id(responses)
    assert by_id["diag"]["result"]["capabilities"] == by_id["init"]["result"]["capabilities"]
    assert (
        by_id["diag"]["result"]["packageMetadataSha256"]
        == by_id["init"]["result"]["packageMetadataSha256"]
    )
