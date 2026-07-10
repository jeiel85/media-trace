from __future__ import annotations

import asyncio
import platform
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import platformdirs
from pydantic import HttpUrl, ValidationError

from mediatrace_worker import __version__
from mediatrace_worker.adapters.chain import build_extractor_chain
from mediatrace_worker.adapters.dash import DashAdapter
from mediatrace_worker.adapters.hls import HlsAdapter
from mediatrace_worker.adapters.registry import create_default_registry
from mediatrace_worker.analyzers.browser import BrowserAnalyzer
from mediatrace_worker.analyzers.contracts import AnalyzerContext
from mediatrace_worker.analyzers.orchestrator import AnalysisOrchestrator
from mediatrace_worker.analyzers.static_html import StaticHtmlAnalyzer
from mediatrace_worker.browser.profile_manager import ProfileManager
from mediatrace_worker.core.capabilities import detect_python_capabilities
from mediatrace_worker.core.inventory import installed_versions, inventory_sha256
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.core.operations import OperationRegistry
from mediatrace_worker.core.self_test import run_offline_self_test
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.protocol.diagnostics import write_stderr
from mediatrace_worker.protocol.errors import WorkerRpcError
from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.messages import (
    PROTOCOL_VERSION,
    AnalysisStartParams,
    BrowserOpenParams,
    BrowserOperationParams,
    CancelEnvelope,
    EventEnvelope,
    RequestEnvelope,
    ResponseEnvelope,
    WorkerHandshakeV2,
    WorkerInitializeParams,
    negotiate_protocol,
    parse_host_envelope,
)
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

Handler = Callable[[RequestEnvelope], Awaitable[dict[str, Any]]]

_EVENT_NAME_BY_STATE: dict[str, str] = {
    "Completed": "analysis.completed",
    "ProtectedMediaDetected": "analysis.completed",
    "Failed": "analysis.failed",
    "Cancelled": "analysis.cancelled",
}


@dataclass(slots=True)
class ProtocolServer:
    reader: FrameReader
    writer: FrameWriter
    operations: OperationRegistry = field(default_factory=OperationRegistry)
    _initialized: bool = False
    _selected_protocol: str | None = None
    _seen_request_ids: set[str] = field(default_factory=lambda: set[str]())
    _http_client: httpx.AsyncClient | None = field(default=None, repr=False)
    _browser_sessions: dict[str, BrowserAnalyzer] = field(
        default_factory=lambda: dict[str, BrowserAnalyzer](), repr=False
    )
    _profile_manager: ProfileManager | None = field(default=None, repr=False)

    async def run(self) -> None:
        try:
            while (raw := await self.reader.read()) is not None:
                try:
                    envelope = parse_host_envelope(raw)
                    self._validate_session(envelope)
                    if isinstance(envelope, RequestEnvelope):
                        if envelope.id in self._seen_request_ids:
                            raise WorkerRpcError("RPC-409", "Duplicate request ID")
                        self._seen_request_ids.add(envelope.id)
                        if len(self._seen_request_ids) > 100_000:
                            raise WorkerRpcError("RPC-429", "Request ID budget exhausted")
                        if await self._handle_request(envelope):
                            return
                    else:
                        await self.operations.cancel(envelope.operationId)
                except ValidationError as exc:
                    request_id = raw.get("id")
                    if isinstance(request_id, str):
                        await self._send_error(
                            request_id,
                            WorkerRpcError(
                                "RPC-400",
                                "Host message did not satisfy the protocol contract",
                                {"errorCount": exc.error_count()},
                            ),
                        )
                    else:
                        raise
                except WorkerRpcError as exc:
                    request_id = raw.get("id")
                    if isinstance(request_id, str):
                        await self._send_error(request_id, exc)
                    else:
                        raise
        finally:
            await self.operations.cancel_all()
            if self._http_client is not None:
                await self._http_client.aclose()

    def _validate_session(self, envelope: RequestEnvelope | CancelEnvelope) -> None:
        if isinstance(envelope, RequestEnvelope) and envelope.method == "worker.initialize":
            if self._initialized:
                raise WorkerRpcError("RPC-409", "Worker is already initialized")
            return
        if not self._initialized or self._selected_protocol is None:
            if isinstance(envelope, RequestEnvelope) and envelope.method in {
                "worker.health",
                "worker.shutdown",
            }:
                return
            raise WorkerRpcError("RPC-428", "worker.initialize is required")
        if envelope.protocol != self._selected_protocol:
            raise WorkerRpcError("RPC-409", "Envelope protocol does not match negotiated protocol")

    async def _handle_request(self, request: RequestEnvelope) -> bool:
        if request.method == "worker.shutdown":
            write_stderr("worker.shutdown", requestId=request.id)
            await self._send_result(request.id, {"accepted": True})
            return True
        handlers: dict[str, Handler] = {
            "worker.initialize": self._initialize,
            "worker.health": self._health,
            "worker.selfTest": self._self_test,
            "diagnostics.snapshot": self._diagnostics_snapshot,
            "analysis.start": self._analysis_start,
            "browser.open": self._browser_open,
            "browser.rescan": self._browser_rescan,
            "browser.close": self._browser_close,
            "download.start": self._not_implemented,
        }
        handler = handlers.get(request.method)
        if handler is None:
            await self._send_error(
                request.id, WorkerRpcError("RPC-404", "Method is not implemented by this worker")
            )
            return False
        try:
            result = await handler(request)
            await self._send_result(request.id, result)
        except (WorkerRpcError, ValidationError) as exc:
            error = (
                exc
                if isinstance(exc, WorkerRpcError)
                else WorkerRpcError(
                    "RPC-400", "Method parameters are invalid", {"errorCount": exc.error_count()}
                )
            )
            await self._send_error(request.id, error)
        return False

    async def _initialize(self, request: RequestEnvelope) -> dict[str, Any]:
        params = WorkerInitializeParams.model_validate(request.params)
        selected = negotiate_protocol(params.supportedProtocolMin, params.supportedProtocolMax)
        if selected is None:
            raise WorkerRpcError("RPC-409", "Worker protocol range is incompatible")
        if request.protocol != selected:
            raise WorkerRpcError("RPC-409", "Initialize envelope must use the selected protocol")
        inventory = installed_versions()
        self._selected_protocol = selected
        self._initialized = True
        handshake = WorkerHandshakeV2(
            selectedProtocol=selected,
            workerVersion=__version__,
            pythonVersion=platform.python_version(),
            packageMetadataSha256=inventory_sha256(inventory),
            capabilities=list(detect_python_capabilities()),
        )
        write_stderr("worker.initialized", protocol=selected)
        return handshake.model_dump(mode="json")

    async def _health(self, _: RequestEnvelope) -> dict[str, Any]:
        return {
            "status": "ready" if self._initialized else "starting",
            "protocolVersion": self._selected_protocol or PROTOCOL_VERSION,
            "workerVersion": __version__,
        }

    async def _self_test(self, _: RequestEnvelope) -> dict[str, Any]:
        return await run_offline_self_test()

    async def _diagnostics_snapshot(self, _: RequestEnvelope) -> dict[str, Any]:
        inventory = installed_versions()
        return {
            "workerVersion": __version__,
            "pythonVersion": platform.python_version(),
            "protocolVersion": self._selected_protocol or PROTOCOL_VERSION,
            "capabilities": list(detect_python_capabilities()),
            "packageMetadataSha256": inventory_sha256(inventory),
            "activeOperations": self.operations.active_count,
        }

    async def _analysis_start(self, request: RequestEnvelope) -> dict[str, Any]:
        params = AnalysisStartParams.model_validate(request.params)
        context = AnalyzerContext(
            operationId=params.operationId,
            pageUrl=HttpUrl(params.pageUrl),
            forceBrowser=params.forceBrowser,
            secretLeaseId=params.secretLeaseId,
        )
        try:
            await self.operations.start(
                params.operationId, lambda: self._run_analysis(params.operationId, context)
            )
        except ValueError as exc:
            raise WorkerRpcError("RPC-409", str(exc)) from exc
        return {"operationId": params.operationId, "accepted": True}

    async def _run_analysis(self, operation_id: str, context: AnalyzerContext) -> None:
        # Browser fallback is intentionally NOT wired into analysis.start: launching a
        # real Chromium session is a distinct, user-initiated step (browser.open/
        # rescan/close below), not a silent automatic fallback inside every analysis.
        # orchestrator.run() already supports both modes via browser_analyzer_factory;
        # this wiring simply doesn't supply one.
        client = self._ensure_http_client()
        host = (urlsplit(str(context.pageUrl)).hostname or "").casefold()
        policy = NetworkTargetPolicy(approved_hosts=frozenset({host}))
        limits = WorkerLimits()
        orchestrator = self._build_orchestrator(client, policy, limits)

        sequence = 0
        try:
            async for evidence in orchestrator.run(context):
                if evidence.kind == "analysis.snapshot":
                    state = evidence.fields.get("state")
                    event_name = _EVENT_NAME_BY_STATE.get(
                        state if isinstance(state, str) else "", "analysis.completed"
                    )
                    await self._send_event(operation_id, event_name, sequence, evidence.fields)
                else:
                    await self._send_event(
                        operation_id,
                        "analysis.evidence",
                        sequence,
                        evidence.model_dump(mode="json"),
                    )
                sequence += 1
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            write_stderr(
                "analysis.run_failed", operationId=operation_id, exceptionType=type(exc).__name__
            )

    def _ensure_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = create_http_client(timeout_seconds=30)
        return self._http_client

    def _build_orchestrator(
        self, client: httpx.AsyncClient, policy: NetworkTargetPolicy, limits: WorkerLimits
    ) -> AnalysisOrchestrator:
        registry = create_default_registry()
        extractor_chain = build_extractor_chain(registry)
        tool_versions = installed_versions()
        return AnalysisOrchestrator(
            extractor_chain=extractor_chain,
            static_html_analyzer=StaticHtmlAnalyzer(client, policy, limits),
            manifest_analyzers={
                "hls": HlsAdapter(client, policy, limits),
                "dash": DashAdapter(client, policy, limits),
            },
            tool_versions=tool_versions,
            configuration_fingerprint=inventory_sha256(tool_versions),
        )

    async def _browser_open(self, request: RequestEnvelope) -> dict[str, Any]:
        params = BrowserOpenParams.model_validate(request.params)
        if params.operationId in self._browser_sessions:
            raise WorkerRpcError("RPC-409", "a browser session already exists for this operation")

        analyzer = BrowserAnalyzer(headed=params.headed)
        if params.profileId is not None:
            analyzer.profile_manager = self._ensure_profile_manager()
            analyzer.profile_id = params.profileId
        context = AnalyzerContext(operationId=params.operationId, pageUrl=HttpUrl(params.pageUrl))

        self._browser_sessions[params.operationId] = analyzer
        try:
            await self.operations.start(
                params.operationId,
                lambda: self._run_browser(params.operationId, analyzer, context),
            )
        except ValueError as exc:
            del self._browser_sessions[params.operationId]
            raise WorkerRpcError("RPC-409", str(exc)) from exc
        return {"operationId": params.operationId, "accepted": True}

    async def _run_browser(
        self, operation_id: str, analyzer: BrowserAnalyzer, context: AnalyzerContext
    ) -> None:
        sequence = 0
        try:
            async for evidence in analyzer.analyze(context):
                await self._send_event(
                    operation_id, "browser.evidence", sequence, evidence.model_dump(mode="json")
                )
                sequence += 1
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            write_stderr(
                "browser.run_failed", operationId=operation_id, exceptionType=type(exc).__name__
            )
        finally:
            self._browser_sessions.pop(operation_id, None)

    async def _browser_rescan(self, request: RequestEnvelope) -> dict[str, Any]:
        params = BrowserOperationParams.model_validate(request.params)
        analyzer = self._browser_sessions.get(params.operationId)
        if analyzer is None:
            raise WorkerRpcError("RPC-404", "no active browser session for this operation")
        try:
            evidence = await analyzer.rescan()
        except RuntimeError as exc:
            raise WorkerRpcError("RPC-409", str(exc)) from exc
        return {"evidence": [item.model_dump(mode="json") for item in evidence]}

    async def _browser_close(self, request: RequestEnvelope) -> dict[str, Any]:
        params = BrowserOperationParams.model_validate(request.params)
        if params.operationId not in self._browser_sessions:
            raise WorkerRpcError("RPC-404", "no active browser session for this operation")
        cancelled = await self.operations.cancel(params.operationId)
        return {"accepted": cancelled}

    def _ensure_profile_manager(self) -> ProfileManager:
        if self._profile_manager is None:
            root = Path(platformdirs.user_data_dir("MediaTrace", "MediaTrace")) / "browser-profiles"
            self._profile_manager = ProfileManager(profiles_root=root)
        return self._profile_manager

    async def _send_event(
        self, operation_id: str, event: str, sequence: int, payload: dict[str, Any]
    ) -> None:
        envelope = EventEnvelope(
            protocol=self._selected_protocol or PROTOCOL_VERSION,
            event=event,
            operationId=operation_id,
            sequence=sequence,
            payload=payload,
        )
        await self.writer.write(envelope.model_dump(mode="json"))

    async def _not_implemented(self, request: RequestEnvelope) -> dict[str, Any]:
        raise WorkerRpcError("RPC-501", f"Method {request.method} is not implemented in this build")

    async def _send_result(self, request_id: str, result: dict[str, Any]) -> None:
        response = ResponseEnvelope(
            protocol=self._selected_protocol or PROTOCOL_VERSION, id=request_id, result=result
        )
        await self.writer.write(response.model_dump(mode="json"))

    async def _send_error(self, request_id: str, error: WorkerRpcError) -> None:
        response = ResponseEnvelope(
            protocol=self._selected_protocol or PROTOCOL_VERSION,
            id=request_id,
            error=error.to_payload(),
        )
        await self.writer.write(response.model_dump(mode="json"))
