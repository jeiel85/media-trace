from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.downloaders.base import (
    BaseDownloadEngine,
    DownloadContext,
    DownloadEngineError,
    ProgressRateLimiter,
)
from mediatrace_worker.downloaders.ffprobe_validate import validate_output
from mediatrace_worker.security.redaction import redact_url
from mediatrace_worker.tooling.ffmpeg_policy import (
    build_protocol_whitelist,
    locate_tool,
    validate_manifest_reference,
)
from mediatrace_worker.tooling.process_runner import (
    ProcessOutputLimitExceeded,
    build_minimal_tool_environment,
    run_allowlisted_process,
)

_POLL_INTERVAL_SECONDS = 1.0
_STDERR_BOUND_CHARS = 4096

# FFmpeg's protocol handlers are layered - e.g. the "https" protocol opens a nested
# "tls" URL internally, which itself opens a nested "tcp" URL - and every nested open
# is checked against the same -protocol_whitelist. Confirmed empirically against a real
# ffmpeg 8.1 binary: "-protocol_whitelist https" alone fails with
# "Protocol 'tls' not on whitelist 'https'!"; "https,tls" still fails on the nested tcp
# open. The whitelist passed to ffmpeg must include the scheme's full transport chain,
# and never anything broader (never "file"/"pipe"/"concat"/etc) than that one chain.
_SCHEME_PROTOCOL_IMPLICATIONS: dict[str, tuple[str, ...]] = {
    "http": ("http", "tcp"),
    "https": ("https", "tls", "tcp"),
    "tcp": ("tcp",),
    "tls": ("tls", "tcp"),
}


class FfmpegDownloadEngine(BaseDownloadEngine):
    """Pulls a plain HLS/DASH manifest directly with FFmpeg (remux only, no transcode).

    Selected when a candidate is a manifest FFmpeg can consume directly - see
    docs/design/07-download-pipeline.md section 2's engine-selection table and
    section 6 ("FFmpeg/FFprobe").
    """

    engine_id = "Ffmpeg"

    async def execute(self, context: DownloadContext) -> AsyncIterator[AnalyzerEvidence]:
        safe_url = redact_url(context.url)
        try:
            scheme = validate_manifest_reference(context.url)
        except ValueError as exc:
            raise DownloadEngineError(
                "DL-001", f"invalid manifest reference for {safe_url}: {exc}"
            ) from exc

        executable = locate_tool("ffmpeg")  # raises TOOL-001 if not found on PATH
        implied_protocols = _SCHEME_PROTOCOL_IMPLICATIONS.get(scheme, (scheme,) if scheme else ())
        protocol_whitelist = build_protocol_whitelist(implied_protocols)

        arguments: list[str] = ["-y", "-hide_banner", "-loglevel", "error"]
        if context.headers:
            header_block = "".join(
                f"{key}: {value}\r\n" for key, value in context.headers.items()
            )
            arguments += ["-headers", header_block]
        arguments += ["-protocol_whitelist", protocol_whitelist]
        arguments += ["-i", context.url]
        # Remux only, no transcode - matches DownloadPlanV1.postProcess.transcode being
        # a hardcoded const-false per the contract schema.
        arguments += ["-c", "copy"]
        arguments += [str(context.output_path)]

        process_task: asyncio.Task[Any] = asyncio.create_task(
            run_allowlisted_process(
                executable,
                tuple(arguments),
                cwd=context.job_directory,
                environment=build_minimal_tool_environment(),
                timeout_seconds=context.timeout_seconds,
            )
        )

        last_size = 0
        rate_limiter = ProgressRateLimiter()
        try:
            while not process_task.done():
                await asyncio.wait({process_task}, timeout=_POLL_INTERVAL_SECONDS)
                try:
                    size = context.output_path.stat().st_size
                except OSError:
                    # Output file not created yet, or a transient race with ffmpeg
                    # writing it - not fatal, just nothing new to report this tick.
                    continue
                if size != last_size:
                    last_size = size
                    if rate_limiter.should_emit():
                        yield self.progress_evidence(bytes_downloaded=last_size)
        except asyncio.CancelledError:
            process_task.cancel()
            raise

        try:
            result = await process_task
        except TimeoutError as exc:
            raise DownloadEngineError(
                "MEDIA-001", f"ffmpeg timed out for {safe_url}", is_retryable=True
            ) from exc
        except ProcessOutputLimitExceeded as exc:
            raise DownloadEngineError(
                "MEDIA-001", f"ffmpeg output exceeded the configured limit for {safe_url}: {exc}"
            ) from exc

        if result.exit_code != 0:
            stderr_text = result.stderr.decode("utf-8", errors="replace")
            if context.url in stderr_text:
                stderr_text = stderr_text.replace(context.url, safe_url)
            stderr_text = stderr_text[:_STDERR_BOUND_CHARS]
            raise DownloadEngineError(
                "MEDIA-001",
                f"ffmpeg exited with code {result.exit_code} for {safe_url}: {stderr_text}",
            )

        # Self-validate this engine's own output as the last step before completing.
        # Propagates MEDIA-002 unmodified on failure - never swallowed.
        summary = await validate_output(
            context.output_path, timeout_seconds=context.timeout_seconds
        )

        size_bytes = context.output_path.stat().st_size
        extra: dict[str, Any] = {
            "durationSeconds": summary.durationSeconds,
            "streamCount": summary.streamCount,
            "codecs": list(summary.codecs),
        }
        yield self.completed_evidence(size_bytes=size_bytes, extra=extra)
