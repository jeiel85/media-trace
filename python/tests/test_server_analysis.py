from __future__ import annotations

from collections.abc import AsyncIterator
from io import BytesIO
from typing import Any
from unittest.mock import patch

import pytest
from pydantic import HttpUrl

from mediatrace_worker.adapters.base import AdapterError, BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.analyzers.orchestrator import AnalysisOrchestrator
from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.messages import RequestEnvelope
from mediatrace_worker.protocol.server import ProtocolServer


class _FakeAdapter(BaseAnalyzerAdapter):
    def __init__(self, adapter_id: str, *, candidate: bool = True, fail: bool = False) -> None:
        super().__init__()
        self.adapter_id = adapter_id
        self.host_patterns = ()
        self._candidate = candidate
        self._fail = fail

    async def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        if self._fail:
            yield self.error_to_evidence(
                AdapterError(engine=self.adapter_id, errorType="Boom", message="boom")
            )
            return
        if self._candidate:
            yield self.candidate_to_evidence(
                MediaCandidate(
                    sourceUrl=HttpUrl("https://cdn.example.com/a.mp4"),
                    mediaType="mp4",
                    engine=self.adapter_id,
                    codec="avc1.640028",
                    width=1280,
                    height=720,
                )
            )


def _fake_orchestrator(*_args: object, **_kwargs: object) -> AnalysisOrchestrator:
    return AnalysisOrchestrator(
        extractor_chain=[_FakeAdapter("yt-dlp")],
        static_html_analyzer=None,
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


class TestAnalysisStart:
    @pytest.mark.asyncio()
    async def test_accepted_immediately_and_streams_events_then_snapshot(self) -> None:
        server, output = await _initialized_server()
        request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="start",
            method="analysis.start",
            params={"operationId": "op-1", "pageUrl": "https://example.test/watch"},
        )
        with patch.object(ProtocolServer, "_build_orchestrator", side_effect=_fake_orchestrator):
            result = await server._analysis_start(request)  # pyright: ignore[reportPrivateUsage]
            assert result == {"operationId": "op-1", "accepted": True}

            task = server.operations._tasks["op-1"]  # pyright: ignore[reportPrivateUsage]
            await task

        frames = await _read_all_frames(output)
        events = [f for f in frames if f.get("kind") == "event"]
        assert all(e["operationId"] == "op-1" for e in events)
        assert [e["sequence"] for e in events] == list(range(len(events)))

        kinds = [e["event"] for e in events]
        assert kinds[-1] == "analysis.completed"
        candidate_events = [e for e in events if e["payload"].get("kind") == "candidate"]
        assert len(candidate_events) == 1

        snapshot = events[-1]["payload"]
        assert snapshot["state"] == "Completed"
        assert len(snapshot["candidates"]) == 1

    @pytest.mark.asyncio()
    async def test_invalid_params_rejected_before_any_task_starts(self) -> None:
        server, _output = await _initialized_server()
        request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="start",
            method="analysis.start",
            params={"url": "https://example.test"},
        )
        with pytest.raises(Exception):  # noqa: B017 - pydantic ValidationError, caught generically by _handle_request in production
            await server._analysis_start(request)  # pyright: ignore[reportPrivateUsage]
        assert server.operations.active_count == 0

    @pytest.mark.asyncio()
    async def test_duplicate_operation_id_rejected(self) -> None:
        server, _output = await _initialized_server()
        request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="start",
            method="analysis.start",
            params={"operationId": "op-dup", "pageUrl": "https://example.test/watch"},
        )
        with patch.object(ProtocolServer, "_build_orchestrator", side_effect=_fake_orchestrator):
            await server._analysis_start(request)  # pyright: ignore[reportPrivateUsage]
            from mediatrace_worker.protocol.errors import WorkerRpcError

            with pytest.raises(WorkerRpcError):
                await server._analysis_start(request)  # pyright: ignore[reportPrivateUsage]

            task = server.operations._tasks["op-dup"]  # pyright: ignore[reportPrivateUsage]
            await task

    @pytest.mark.asyncio()
    async def test_all_stages_failing_yields_failed_state(self) -> None:
        server, output = await _initialized_server()
        request = RequestEnvelope(
            protocol="1.0",
            kind="request",
            id="start",
            method="analysis.start",
            params={"operationId": "op-fail", "pageUrl": "https://example.test/broken"},
        )

        def _failing_orchestrator(*_a: object, **_k: object) -> AnalysisOrchestrator:
            return AnalysisOrchestrator(
                extractor_chain=[_FakeAdapter("yt-dlp", fail=True)],
                static_html_analyzer=None,
            )

        with patch.object(ProtocolServer, "_build_orchestrator", side_effect=_failing_orchestrator):
            await server._analysis_start(request)  # pyright: ignore[reportPrivateUsage]
            task = server.operations._tasks["op-fail"]  # pyright: ignore[reportPrivateUsage]
            await task

        frames = await _read_all_frames(output)
        events = [f for f in frames if f.get("kind") == "event"]
        assert events[-1]["event"] == "analysis.failed"
        assert events[-1]["payload"]["state"] == "Failed"
