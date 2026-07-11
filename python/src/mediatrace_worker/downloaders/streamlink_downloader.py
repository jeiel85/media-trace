from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import BinaryIO, cast

import streamlink
from streamlink.stream.stream import StreamIO

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.downloaders.base import (
    BaseDownloadEngine,
    DownloadContext,
    DownloadEngineError,
    ProgressRateLimiter,
)
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected
from mediatrace_worker.security.redaction import redact_url, redact_value

# Matches tooling/process_runner.py's _READ_CHUNK_BYTES convention.
_READ_CHUNK_BYTES = 64 * 1024


def _safe_exception_text(exc: BaseException) -> str:
    """Renders an exception's text with any embedded URL/secret material redacted.

    Third-party exception text (streamlink's, in particular) can embed the
    resolved URL it failed on; this never surfaces that raw, matching the
    project-wide "never leak the raw URL/headers" rule (see
    mediatrace_worker/security/redaction.py). redact_value's signature returns
    ``Any`` because it recurses over arbitrary structures, but given a ``str``
    input it always returns a ``str``.
    """
    return cast(str, redact_value(str(exc)))[:500]


class StreamlinkDownloadEngine(BaseDownloadEngine):
    """Recording engine backed by Streamlink's stream reader (not the CLI).

    Mirrors adapters/streamlink.py's session/streams() call style, but this is
    recording mode: instead of enumerating candidates it opens exactly one
    selected Stream and copies its bytes into context.output_path.
    """

    engine_id = "Streamlink"

    def __init__(self, policy: NetworkTargetPolicy) -> None:
        self._policy = policy

    async def execute(self, context: DownloadContext) -> AsyncIterator[AnalyzerEvidence]:
        quality = context.format_selector or "best"
        output_handle: BinaryIO | None = None
        stream_io: StreamIO | None = None
        # streamlink performs its own internal HTTP requests that this validation cannot
        # mediate per-request; this is the one interceptable request (the top-level URL
        # streamlink is launched against).
        try:
            await self._policy.validate_url(context.url)
        except NetworkTargetRejected as exc:
            raise DownloadEngineError(
                "DL-001",
                f"network target rejected for {redact_url(context.url)}: {exc}",
                is_retryable=False,
            ) from exc
        try:
            # streamlink's package __init__ imports Streamlink from streamlink.session
            # without listing it in __all__; this is still the real public session class
            # (same private-import situation as adapters/streamlink.py).
            session = streamlink.Streamlink()  # pyright: ignore[reportPrivateImportUsage]
            if context.headers:
                session.http.headers.update(context.headers)

            # Streamlink.streams()'s **params is unannotated in the installed stub, which
            # taints the inferred signature even though this call passes only a URL.
            streams = await asyncio.to_thread(
                session.streams,  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
                context.url,
            )
            if not streams:
                raise DownloadEngineError(
                    "DL-001", "streamlink returned no streams", is_retryable=False
                )
            stream_obj = streams.get(quality)
            if stream_obj is None:
                raise DownloadEngineError(
                    "DL-001",
                    f"requested stream quality is not available: {quality}",
                    is_retryable=False,
                )

            stream_io = await asyncio.to_thread(stream_obj.open)

            bytes_downloaded = 0
            timed_out = False
            output_handle = context.output_path.open("wb")
            rate_limiter = ProgressRateLimiter()
            try:
                async with asyncio.timeout(context.timeout_seconds):
                    while True:
                        chunk = await asyncio.to_thread(stream_io.read, _READ_CHUNK_BYTES)
                        if not chunk:
                            break
                        output_handle.write(chunk)
                        bytes_downloaded += len(chunk)
                        if rate_limiter.should_emit():
                            yield self.progress_evidence(
                                bytes_downloaded=bytes_downloaded, total_bytes=None
                            )
            except TimeoutError:
                timed_out = True

            if timed_out and bytes_downloaded == 0:
                raise DownloadEngineError(
                    "DL-001", "no data received before timeout", is_retryable=False
                )
        except asyncio.CancelledError:
            raise
        except DownloadEngineError:
            raise
        except streamlink.NoPluginError as exc:  # pyright: ignore[reportPrivateImportUsage]
            raise DownloadEngineError(
                "EXT-002",
                f"no streamlink plugin for {redact_url(context.url)}",
                is_retryable=True,
            ) from exc
        except streamlink.PluginError as exc:  # pyright: ignore[reportPrivateImportUsage]
            raise DownloadEngineError(
                "EXT-002",
                f"streamlink plugin error: {_safe_exception_text(exc)}",
                is_retryable=True,
            ) from exc
        except Exception as exc:
            raise DownloadEngineError(
                "DL-001",
                f"streamlink download failed: {_safe_exception_text(exc)}",
                is_retryable=False,
            ) from exc
        finally:
            if output_handle is not None:
                output_handle.flush()
                output_handle.close()
            if stream_io is not None:
                stream_io.close()

        size_bytes = context.output_path.stat().st_size
        yield self.completed_evidence(size_bytes=size_bytes)
