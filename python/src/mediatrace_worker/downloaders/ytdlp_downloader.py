from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, cast

import yt_dlp
from yt_dlp.utils import DownloadError

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.downloaders.base import (
    BaseDownloadEngine,
    DownloadContext,
    DownloadEngineError,
    ProgressRateLimiter,
)
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected
from mediatrace_worker.security.redaction import redact_url

# Keyword sniffing on yt-dlp's (never-surfaced) exception text only, purely to route
# between EXT-001 (transient/recoverable) and DL-003 (the signed URL/session this plan
# carried is dead; a fresh analysis is needed) - see docs/design/11-errors-observability.md.
# The raw exception text itself is never included in a DownloadEngineError message; per
# that doc, "third-party exception text is never shown raw".
_EXPIRED_MARKERS: tuple[str, ...] = ("401", "403", "410", "expired", "unauthorized", "forbidden")


class YtDlpDownloadEngine(BaseDownloadEngine):
    engine_id = "YtDlp"

    def __init__(self, policy: NetworkTargetPolicy) -> None:
        self._policy = policy

    def _build_options(self, context: DownloadContext) -> dict[str, Any]:
        options: dict[str, Any] = {
            "format": context.format_selector,
            "outtmpl": str(context.output_path),
            "skip_download": False,
            "noplaylist": True,
            "ignoreconfig": True,
            "quiet": True,
            "no_warnings": False,
            "socket_timeout": context.timeout_seconds,
        }
        if context.headers:
            options["http_headers"] = dict(context.headers)
        return options

    def _progress_evidence_from_hook(self, status: dict[str, Any]) -> AnalyzerEvidence | None:
        if status.get("status") != "downloading":
            # "error"/"finished" hook statuses are per-format (a video+audio download
            # fires "finished" twice, once per component, before muxing) and therefore
            # not reliable completion signals; final completion is decided below from
            # the actual file yt-dlp leaves on disk once ydl.download() returns.
            return None
        downloaded = status.get("downloaded_bytes")
        if not isinstance(downloaded, int):
            return None
        total = status.get("total_bytes")
        if not isinstance(total, int):
            total = status.get("total_bytes_estimate")
        if not isinstance(total, int):
            total = None
        speed = status.get("speed")
        rate = float(speed) if isinstance(speed, (int, float)) else None
        return self.progress_evidence(
            bytes_downloaded=downloaded, total_bytes=total, rate_per_second=rate
        )

    def _map_download_error(
        self, exc: DownloadError, context: DownloadContext
    ) -> DownloadEngineError:
        text = str(exc).lower()
        safe_url = redact_url(context.url)
        if any(marker in text for marker in _EXPIRED_MARKERS):
            return DownloadEngineError(
                "DL-003",
                f"yt-dlp reported the resource as expired or unauthorized for {safe_url}",
                is_retryable=True,
            )
        return DownloadEngineError(
            "EXT-001",
            f"yt-dlp reported a recoverable extraction failure for {safe_url}",
            is_retryable=True,
        )

    async def execute(self, context: DownloadContext) -> AsyncIterator[AnalyzerEvidence]:
        if context.format_selector is None:
            raise DownloadEngineError("DL-001", "format_selector is required for YtDlp engine")

        # yt-dlp performs its own internal HTTP requests that this validation cannot
        # mediate per-request; this is the one interceptable request (the top-level
        # URL yt-dlp is launched against).
        try:
            await self._policy.validate_url(context.url)
        except NetworkTargetRejected as exc:
            raise DownloadEngineError(
                "DL-001",
                f"network target rejected for {redact_url(context.url)}: {exc}",
                is_retryable=False,
            ) from exc

        options = self._build_options(context)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        def progress_hook(status: dict[str, Any]) -> None:
            # Called synchronously by yt-dlp on the download thread (see
            # asyncio.to_thread(run_download) below) - never touch the queue directly
            # from here, always hop back onto the event loop thread.
            loop.call_soon_threadsafe(queue.put_nowait, status)

        options["progress_hooks"] = [progress_hook]

        def run_download() -> None:
            # yt_dlp is an untyped third-party package; its constructor and .download()
            # are inferred as Any/Unknown by pyright, matching the existing style in
            # adapters/ytdlp.py (cast(Any, options) there too).
            with yt_dlp.YoutubeDL(cast(Any, options)) as ydl:
                ydl.download([context.url])

        download_task: asyncio.Task[None] = asyncio.create_task(asyncio.to_thread(run_download))
        download_task.add_done_callback(
            lambda _task: loop.call_soon_threadsafe(queue.put_nowait, None)
        )

        rate_limiter = ProgressRateLimiter()
        try:
            while True:
                status = await queue.get()
                if status is None:
                    break
                evidence = self._progress_evidence_from_hook(status)
                if evidence is not None and rate_limiter.should_emit():
                    yield evidence
            await download_task
        except DownloadError as exc:
            raise self._map_download_error(exc, context) from exc
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise DownloadEngineError(
                "DL-001", f"yt-dlp engine failed for {redact_url(context.url)}"
            ) from exc
        finally:
            if not download_task.done():
                download_task.cancel()

        try:
            size_bytes = context.output_path.stat().st_size
        except OSError as exc:
            raise DownloadEngineError(
                "DL-001",
                f"yt-dlp completed without producing output for {redact_url(context.url)}",
            ) from exc

        yield self.completed_evidence(size_bytes=size_bytes)
