from __future__ import annotations

import asyncio
import platform
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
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
from mediatrace_worker.analyzers.declarative_rule_analyzer import DeclarativeRuleAnalyzer
from mediatrace_worker.analyzers.orchestrator import AnalysisOrchestrator
from mediatrace_worker.analyzers.static_html import StaticHtmlAnalyzer
from mediatrace_worker.browser.profile_manager import ProfileManager
from mediatrace_worker.core.capabilities import detect_python_capabilities
from mediatrace_worker.core.inventory import installed_versions, inventory_sha256
from mediatrace_worker.core.leases import (
    LeaseDescriptor,
    LeaseError,
    find_lease,
    redeem_secret,
    resolve_job_directory,
)
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.core.operations import OperationRegistry
from mediatrace_worker.core.self_test import run_offline_self_test
from mediatrace_worker.downloaders.base import (
    BaseDownloadEngine,
    DownloadContext,
    DownloadEngineError,
)
from mediatrace_worker.downloaders.ffmpeg_engine import FfmpegDownloadEngine
from mediatrace_worker.downloaders.ffprobe_validate import FfprobeSummary, validate_output
from mediatrace_worker.downloaders.httpx_downloader import HttpxDownloadEngine
from mediatrace_worker.downloaders.streamlink_downloader import StreamlinkDownloadEngine
from mediatrace_worker.downloaders.ytdlp_downloader import YtDlpDownloadEngine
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
    DownloadStartParams,
    EventEnvelope,
    RequestEnvelope,
    ResponseEnvelope,
    WorkerHandshakeV2,
    WorkerInitializeParams,
    negotiate_protocol,
    parse_host_envelope,
)
from mediatrace_worker.rules.loader import LoadedSiteRule, SiteRuleLoader
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

Handler = Callable[[RequestEnvelope], Awaitable[dict[str, Any]]]

_EVENT_NAME_BY_STATE: dict[str, str] = {
    "Completed": "analysis.completed",
    "ProtectedMediaDetected": "analysis.completed",
    "Failed": "analysis.failed",
    "Cancelled": "analysis.cancelled",
}


def _find_lease_optional(leases: list[LeaseDescriptor], purpose: str) -> LeaseDescriptor | None:
    matches = [lease for lease in leases if lease.purpose == purpose]
    return matches[0] if matches else None


def _ffprobe_summary_from_fields(fields: dict[str, Any] | None) -> FfprobeSummary | None:
    """Recovers FfprobeSummary from FfmpegDownloadEngine's own completed-evidence fields.

    FfmpegDownloadEngine self-validates via ffprobe as the last step of execute() and
    reports the result through completed_evidence(extra=...) - this reads that same
    data back out instead of re-running ffprobe a second time in _run_download.
    """
    if not fields:
        return None
    stream_count = fields.get("streamCount")
    codecs_raw = fields.get("codecs")
    if not isinstance(stream_count, int) or not isinstance(codecs_raw, list):
        return None
    codecs_list = cast("list[object]", codecs_raw)
    duration = fields.get("durationSeconds")
    return FfprobeSummary(
        durationSeconds=float(duration) if isinstance(duration, (int, float)) else None,
        streamCount=stream_count,
        codecs=tuple(codec for codec in codecs_list if isinstance(codec, str)),
        container=None,
    )


def _site_rule_summary(item: LoadedSiteRule) -> dict[str, Any]:
    """Maps one loaded rule file to the flat dict the host persists into site_rules 1:1.

    A rule that failed validation (``item.rule is None``) still identifies its source
    file and carries its error, but reports placeholder id/version/priority/hostPatterns
    the C# host's non-nullable columns can tolerate rather than nulls.
    """
    loaded_at = item.loaded_at_utc.isoformat().replace("+00:00", "Z")
    if item.rule is not None:
        return {
            "id": item.rule.id,
            "version": item.rule.version,
            "priority": item.rule.priority,
            "hostPatterns": list(item.rule.hostPatterns),
            "enabled": item.rule.enabled,
            "sourcePath": item.source_path,
            "validationError": None,
            "loadedAtUtc": loaded_at,
        }
    return {
        "id": Path(item.source_path).stem,
        "version": "0.0.0",
        "priority": 0,
        "hostPatterns": [],
        "enabled": False,
        "sourcePath": item.source_path,
        "validationError": item.validation_error,
        "loadedAtUtc": loaded_at,
    }


def _download_terminal_payload(
    *, error: BaseException | None = None, summary: FfprobeSummary | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    if error is not None:
        if isinstance(error, DownloadEngineError):
            # DownloadEngineError's own message is already redacted by contract (see
            # downloaders/base.py) - safe to surface verbatim.
            code, is_retryable, safe_message = error.code, error.is_retryable, str(error)[:4000]
        elif isinstance(error, LeaseError):
            # LeaseError messages (core/leases.py) only ever reference an opaque lease
            # id or a generic shape/expiry description - never a raw URL or header
            # value - so they are also safe to surface verbatim. SEC-001 ("secret lease
            # failure") is the specific typed code for this whole exception family.
            code, is_retryable, safe_message = "SEC-001", False, str(error)[:4000]
        else:
            # Any other exception type is NOT guaranteed redacted (e.g. a raw httpx/
            # yt-dlp/streamlink exception can embed the resolved URL or headers in its
            # own message) - never put str(exc) on the wire here. Only the exception
            # type name is safe, matching orchestrator.py's StageRun.error_code pattern
            # for the analogous analysis-side case.
            code, is_retryable = "DL-001", False
            safe_message = f"the download failed unexpectedly ({type(error).__name__})"
        payload["error"] = {
            "contractVersion": 1,
            "code": code,
            "severity": "Error",
            "userMessageKey": "error.download.failed",
            "safeTechnicalMessage": safe_message,
            "isRetryable": is_retryable,
            "recommendedAction": "Reanalyze"
            if code == "DL-003"
            else ("Retry" if is_retryable else "None"),
            "safeContext": {},
        }
    if summary is not None:
        payload["ffprobe"] = {
            "durationSeconds": summary.durationSeconds,
            "streamCount": summary.streamCount,
            "codecs": list(summary.codecs),
            "container": summary.container,
        }
    return payload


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
            "rules.reload": self._rules_reload,
            "analysis.start": self._analysis_start,
            "browser.open": self._browser_open,
            "browser.rescan": self._browser_rescan,
            "browser.close": self._browser_close,
            "download.start": self._download_start,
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

    async def _rules_reload(self, _: RequestEnvelope) -> dict[str, Any]:
        loaded = SiteRuleLoader().load_all()
        return {"rules": [_site_rule_summary(item) for item in loaded]}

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
        registry = create_default_registry(policy)
        extractor_chain = build_extractor_chain(registry)
        tool_versions = installed_versions()
        return AnalysisOrchestrator(
            extractor_chain=extractor_chain,
            static_html_analyzer=StaticHtmlAnalyzer(client, policy, limits),
            declarative_rule_analyzer=DeclarativeRuleAnalyzer(
                client, policy, limits, SiteRuleLoader()
            ),
            manifest_analyzers={
                "hls": HlsAdapter(client, policy, limits),
                "dash": DashAdapter(client, policy, limits),
            },
            tool_versions=tool_versions,
            configuration_fingerprint=inventory_sha256(tool_versions),
        )

    async def _download_start(self, request: RequestEnvelope) -> dict[str, Any]:
        params = DownloadStartParams.model_validate(request.params)
        try:
            await self.operations.start(
                params.operationId, lambda: self._run_download(params.operationId, params)
            )
        except ValueError as exc:
            raise WorkerRpcError("RPC-409", str(exc)) from exc
        return {"operationId": params.operationId, "accepted": True}

    async def _run_download(self, operation_id: str, params: DownloadStartParams) -> None:
        sequence = 0
        state = "Failed"
        error: BaseException | None = None
        summary: FfprobeSummary | None = None
        try:
            job_directory = resolve_job_directory(params.jobDirectoryLease)
            context = self._build_download_context(params, job_directory.path)
            engine = self._select_download_engine(params.engine, context)

            completed_fields: dict[str, Any] | None = None
            async for evidence in engine.execute(context):
                if evidence.kind == "download.completed":
                    completed_fields = evidence.fields
                await self._send_event(
                    operation_id, "download.evidence", sequence, evidence.model_dump(mode="json")
                )
                sequence += 1

            # FfmpegDownloadEngine already self-validates its own output via ffprobe as
            # the last step of execute() and reports the summary in its own completed
            # evidence's fields; every other engine doesn't self-validate, so this is
            # the one place those attempts get the same mandatory FFprobe gate
            # (07-download-pipeline.md section 8: "Worker reports execution success with
            # temp output and FFprobe summary") without running ffprobe a second time
            # over what Ffmpeg's engine already validated.
            summary = (
                _ffprobe_summary_from_fields(completed_fields)
                if params.engine == "Ffmpeg"
                else await validate_output(
                    context.output_path, timeout_seconds=float(params.limits.timeoutSeconds)
                )
            )
            state = "Completed"
        except asyncio.CancelledError:
            await self._send_event(
                operation_id, "download.cancelled", sequence, _download_terminal_payload()
            )
            raise
        except (DownloadEngineError, LeaseError, ValueError) as exc:
            error = exc
        except Exception as exc:
            write_stderr(
                "download.run_failed", operationId=operation_id, exceptionType=type(exc).__name__
            )
            error = exc

        event_name = "download.completed" if state == "Completed" else "download.failed"
        await self._send_event(
            operation_id,
            event_name,
            sequence,
            _download_terminal_payload(error=error, summary=summary),
        )

    def _select_download_engine(self, engine: str, context: DownloadContext) -> BaseDownloadEngine:
        # Every engine gets the same re-resolve-before-use policy check on the download's
        # own top-level URL (38-private-v1-security-baseline.md section 3, item 6), scoped
        # to that URL's own host - it was already approved once during analysis, but a
        # download is a distinct, later network operation and DNS-rebinding protection
        # requires re-validating rather than trusting the earlier analysis-time check.
        host = (urlsplit(context.url).hostname or "").casefold()
        policy = NetworkTargetPolicy(approved_hosts=frozenset({host}))
        if engine == "Httpx":
            client = self._ensure_http_client()
            return HttpxDownloadEngine(client, policy)
        if engine == "YtDlp":
            return YtDlpDownloadEngine(policy)
        if engine == "Streamlink":
            return StreamlinkDownloadEngine(policy)
        if engine == "Ffmpeg":
            client = self._ensure_http_client()
            return FfmpegDownloadEngine(client, policy, WorkerLimits())
        raise DownloadEngineError("DL-001", f"unknown download engine: {engine}")

    def _build_download_context(
        self, params: DownloadStartParams, job_directory: Path
    ) -> DownloadContext:
        url_purpose = "page-url" if params.engine in ("YtDlp", "Streamlink") else "direct-url"
        url_content = redeem_secret(find_lease(params.secretLeases, url_purpose))
        if not url_content.url:
            raise DownloadEngineError("SEC-001", f"{url_purpose} lease did not carry a url")

        format_selector: str | None = None
        format_lease = _find_lease_optional(params.secretLeases, "format-selection")
        if format_lease is not None:
            format_selector = redeem_secret(format_lease).formatKey

        headers: dict[str, str] = {}
        headers_lease = _find_lease_optional(params.secretLeases, "request-headers")
        if headers_lease is not None:
            headers = redeem_secret(headers_lease).headers

        return DownloadContext(
            operation_id=params.operationId,
            job_directory=job_directory,
            temporary_relative_file_name=params.temporaryRelativeFileName,
            url=url_content.url,
            format_selector=format_selector,
            headers=headers,
            timeout_seconds=params.limits.timeoutSeconds,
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
