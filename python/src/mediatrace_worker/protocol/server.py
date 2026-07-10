from __future__ import annotations

import platform
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from mediatrace_worker import __version__
from mediatrace_worker.core.capabilities import detect_python_capabilities
from mediatrace_worker.core.inventory import installed_versions, inventory_sha256
from mediatrace_worker.core.operations import OperationRegistry
from mediatrace_worker.core.self_test import run_offline_self_test
from mediatrace_worker.protocol.diagnostics import write_stderr
from mediatrace_worker.protocol.errors import WorkerRpcError
from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.messages import (
    PROTOCOL_VERSION,
    CancelEnvelope,
    RequestEnvelope,
    ResponseEnvelope,
    WorkerHandshakeV2,
    WorkerInitializeParams,
    negotiate_protocol,
    parse_host_envelope,
)

Handler = Callable[[RequestEnvelope], Awaitable[dict[str, Any]]]


@dataclass(slots=True)
class ProtocolServer:
    reader: FrameReader
    writer: FrameWriter
    operations: OperationRegistry = field(default_factory=OperationRegistry)
    _initialized: bool = False
    _selected_protocol: str | None = None
    _seen_request_ids: set[str] = field(default_factory=lambda: set[str]())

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
            "analysis.start": self._not_implemented,
            "browser.open": self._not_implemented,
            "browser.rescan": self._not_implemented,
            "browser.close": self._not_implemented,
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
