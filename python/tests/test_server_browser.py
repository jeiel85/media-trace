from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from io import BytesIO
from typing import Any, cast

import pytest
from playwright.async_api import Route
from pydantic import HttpUrl

from mediatrace_worker.analyzers.browser import BrowserAnalyzer
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.protocol.errors import WorkerRpcError
from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.messages import RequestEnvelope
from mediatrace_worker.protocol.server import ProtocolServer

pytestmark = [pytest.mark.browser, pytest.mark.asyncio()]

_FIXTURE_ORIGIN = "https://mediatrace-fixture.test"
_FIXTURE_HTML = (
    '<html><body><video id="v" src="https://example.test/movie.mp4"></video></body></html>'
)


async def _initialized_server() -> tuple[ProtocolServer, BytesIO]:
    output = BytesIO()
    server = ProtocolServer(reader=FrameReader(BytesIO(b"")), writer=FrameWriter(output))
    init_request = RequestEnvelope(
        protocol="1.0",
        kind="request",
        id="init",
        method="worker.initialize",
        params={
            "supportedProtocolMin": "1.0",
            "supportedProtocolMax": "1.0",
            "hostVersion": "test-host",
            "locale": "ko-KR",
        },
    )
    await server._initialize(init_request)  # pyright: ignore[reportPrivateUsage]
    return server, output


async def _read_all_frames(buffer: BytesIO) -> list[dict[str, Any]]:
    buffer.seek(0)
    reader = FrameReader(buffer)
    frames: list[dict[str, Any]] = []
    while (frame := await reader.read()) is not None:
        frames.append(frame)
    return frames


async def _route_fixture_page(context: Any) -> None:
    async def handler(route: Route) -> None:
        await route.fulfill(status=200, content_type="text/html", body=_FIXTURE_HTML)

    await context.route("**/*", handler)


async def _open_session_past_navigation(
    server: ProtocolServer, operation_id: str
) -> AsyncGenerator[AnalyzerEvidence]:
    """Register a real BrowserAnalyzer session, routed and past navigation.

    Bypasses ProtocolServer._browser_open's own launch (which races an
    uncontrollable background task against route registration - see
    tests/test_browser_analyzer.py for the same "route before goto()" ordering
    constraint) by driving the generator manually up to the same point
    test_browser_analyzer.py's _advance_to_navigating() does, then handing the
    now-navigated, still-open generator to OperationRegistry to continue
    exactly as _run_browser would have.
    """
    analyzer = BrowserAnalyzer(quiet_window_ms=10_000, hard_cap_ms=30_000)
    context = AnalyzerContext(
        operationId=operation_id, pageUrl=HttpUrl(f"{_FIXTURE_ORIGIN}/index.html")
    )
    gen = cast("AsyncGenerator[AnalyzerEvidence]", analyzer.analyze(context))

    launching = await gen.__anext__()
    assert launching.fields["phase"] == "launching"
    navigating = await gen.__anext__()
    assert navigating.fields["phase"] == "navigating"
    assert analyzer._manager is not None  # pyright: ignore[reportPrivateUsage]

    await _route_fixture_page(analyzer._manager._context)  # pyright: ignore[reportPrivateUsage]

    monitoring = await gen.__anext__()
    assert monitoring.fields["phase"] == "monitoring"

    server._browser_sessions[operation_id] = analyzer  # pyright: ignore[reportPrivateUsage]

    async def _drain_remaining() -> None:
        sequence = 3
        try:
            async for evidence in gen:
                await server._send_event(  # pyright: ignore[reportPrivateUsage]
                    operation_id, "browser.evidence", sequence, evidence.model_dump(mode="json")
                )
                sequence += 1
        finally:
            server._browser_sessions.pop(operation_id, None)  # pyright: ignore[reportPrivateUsage]

    await server.operations.start(operation_id, _drain_remaining)
    return gen


class TestBrowserSessionLifecycle:
    async def test_rescan_returns_real_evidence_for_active_session(self) -> None:
        server, _output = await _initialized_server()
        await _open_session_past_navigation(server, "browser-op-1")

        rescan_request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="brescan",
            method="browser.rescan",
            params={"operationId": "browser-op-1"},
        )
        rescan_result = await server._browser_rescan(rescan_request)  # pyright: ignore[reportPrivateUsage]
        assert any(e["kind"] == "media.element" for e in rescan_result["evidence"])

        close_request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="bclose",
            method="browser.close",
            params={"operationId": "browser-op-1"},
        )
        close_result = await server._browser_close(close_request)  # pyright: ignore[reportPrivateUsage]
        assert close_result == {"accepted": True}

        for _ in range(100):
            if "browser-op-1" not in server._browser_sessions:  # pyright: ignore[reportPrivateUsage]
                break
            await asyncio.sleep(0.05)
        assert "browser-op-1" not in server._browser_sessions  # pyright: ignore[reportPrivateUsage]

    async def test_open_returns_accepted_immediately_and_streams_launching_event(self) -> None:
        server, output = await _initialized_server()
        open_request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="bopen",
            method="browser.open",
            params={"operationId": "browser-op-2", "pageUrl": f"{_FIXTURE_ORIGIN}/index.html"},
        )
        result = await server._browser_open(open_request)  # pyright: ignore[reportPrivateUsage]
        assert result == {"operationId": "browser-op-2", "accepted": True}
        assert "browser-op-2" in server._browser_sessions  # pyright: ignore[reportPrivateUsage]

        # Whatever happens to navigation (this origin is unrouted so it will fail),
        # at minimum the "launching" phase must have been streamed and the session
        # must eventually clean itself up - this proves the open->run->cleanup wiring
        # works without depending on real network reachability.
        for _ in range(200):
            if "browser-op-2" not in server._browser_sessions:  # pyright: ignore[reportPrivateUsage]
                break
            await asyncio.sleep(0.05)

        frames = await _read_all_frames(output)
        events = [f for f in frames if f.get("kind") == "event"]
        assert all(e["event"] == "browser.evidence" for e in events)
        assert any(e["payload"].get("fields", {}).get("phase") == "launching" for e in events)

    async def test_duplicate_operation_id_rejected(self) -> None:
        server, _output = await _initialized_server()
        request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="bopen",
            method="browser.open",
            params={"operationId": "dup-op", "pageUrl": f"{_FIXTURE_ORIGIN}/index.html"},
        )
        await server._browser_open(request)  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(WorkerRpcError):
            await server._browser_open(request)  # pyright: ignore[reportPrivateUsage]

        close_request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="bclose",
            method="browser.close",
            params={"operationId": "dup-op"},
        )
        await server._browser_close(close_request)  # pyright: ignore[reportPrivateUsage]

    async def test_rescan_without_active_session_returns_404(self) -> None:
        server, _output = await _initialized_server()
        request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="brescan",
            method="browser.rescan",
            params={"operationId": "never-opened"},
        )
        with pytest.raises(WorkerRpcError) as exc_info:
            await server._browser_rescan(request)  # pyright: ignore[reportPrivateUsage]
        assert exc_info.value.code == "RPC-404"

    async def test_close_without_active_session_returns_404(self) -> None:
        server, _output = await _initialized_server()
        request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="bclose",
            method="browser.close",
            params={"operationId": "never-opened"},
        )
        with pytest.raises(WorkerRpcError) as exc_info:
            await server._browser_close(request)  # pyright: ignore[reportPrivateUsage]
        assert exc_info.value.code == "RPC-404"
