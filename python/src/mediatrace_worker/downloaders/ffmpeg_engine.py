from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.downloaders.base import (
    BaseDownloadEngine,
    DownloadContext,
    DownloadEngineError,
    ProgressRateLimiter,
)
from mediatrace_worker.downloaders.ffprobe_validate import validate_output
from mediatrace_worker.http.fetch import DEFAULT_ALLOWED_CONTENT_TYPES, FetchRejected, bounded_fetch
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected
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

# Matches any absolute http(s) URL embedded in fetched manifest text - HLS segment/key
# URIs, DASH BaseURL/SegmentTemplate media attributes, etc. FFmpeg resolves all of these
# itself once it starts demuxing the manifest via -i, entirely outside NetworkTargetPolicy's
# per-request mediation (38-private-v1-security-baseline.md section 3, item 7: "Validate
# HLS playlists, segment/key/subtitle URIs, DASH BaseURL and segment templates"). A generic
# text scan (rather than a format-specific HLS/DASH parser) deliberately trades precision
# for coverage across both formats and any future one, and errs toward over-matching -
# a spurious match only blocks a download (fail closed), never allows an unvalidated fetch.
_ABSOLUTE_URL_RE = re.compile(r'https?://[^\s"\'<>]+', re.IGNORECASE)
# Trailing characters a URL match can pick up from surrounding markup/punctuation
# (an XML attribute's closing quote, a trailing comma in a JSON-ish blob, ...).
_URL_TRAILING_PUNCTUATION = ".,;:)>\"'"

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

    def __init__(
        self, client: httpx.AsyncClient, policy: NetworkTargetPolicy, limits: WorkerLimits
    ) -> None:
        self._client = client
        self._policy = policy
        self._limits = limits

    async def execute(self, context: DownloadContext) -> AsyncIterator[AnalyzerEvidence]:
        safe_url = redact_url(context.url)
        try:
            scheme = validate_manifest_reference(context.url)
        except ValueError as exc:
            raise DownloadEngineError(
                "DL-001", f"invalid manifest reference for {safe_url}: {exc}"
            ) from exc

        # Also validates context.url itself (bounded_fetch checks the entry URL before
        # every request, same as every redirect hop), so no separate top-level check
        # is needed here.
        await self._validate_nested_manifest_references(context.url, safe_url)

        executable = locate_tool("ffmpeg")  # raises TOOL-001 if not found on PATH
        implied_protocols = _SCHEME_PROTOCOL_IMPLICATIONS.get(scheme, (scheme,) if scheme else ())
        protocol_whitelist = build_protocol_whitelist(implied_protocols)

        arguments: list[str] = ["-y", "-hide_banner", "-loglevel", "error"]
        if context.headers:
            header_block = "".join(f"{key}: {value}\r\n" for key, value in context.headers.items())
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

    async def _validate_nested_manifest_references(self, url: str, safe_url: str) -> None:
        """Fetches the manifest and validates every absolute URL it references.

        FFmpeg fetches HLS/DASH manifests itself via ``-protocol_whitelist``, which only
        constrains the URI *scheme*, never the target host - a manifest whose segments,
        keys or DASH BaseURL/SegmentTemplate point at an unapproved host would otherwise
        reach that host through FFmpeg's own network stack with no NetworkTargetPolicy
        mediation at all. Fetching and scanning the manifest text here, before FFmpeg ever
        runs, closes that gap: every reference is validated up front and the whole
        download is rejected (fail closed) if any of them isn't approved.
        """
        try:
            result = await bounded_fetch(
                self._client,
                url,
                policy=self._policy,
                max_bytes=self._limits.maxManifestBytes,
                max_redirects=self._limits.maxRedirects,
                allowed_content_types=DEFAULT_ALLOWED_CONTENT_TYPES,
            )
        except FetchRejected as exc:
            raise DownloadEngineError(
                "DL-001", f"manifest fetch rejected for {safe_url}: {exc}", is_retryable=False
            ) from exc
        except NetworkTargetRejected as exc:
            raise DownloadEngineError(
                "DL-001", f"network target rejected for {safe_url}: {exc}", is_retryable=False
            ) from exc

        manifest_text = result.body.decode("utf-8", errors="replace")
        seen: set[str] = set()
        for match in _ABSOLUTE_URL_RE.finditer(manifest_text):
            nested_url = match.group(0).rstrip(_URL_TRAILING_PUNCTUATION)
            if nested_url in seen:
                continue
            seen.add(nested_url)
            try:
                await self._policy.validate_url(nested_url)
            except NetworkTargetRejected as exc:
                raise DownloadEngineError(
                    "DL-001",
                    f"manifest references a network target rejected by policy: {exc}",
                    is_retryable=False,
                ) from exc
