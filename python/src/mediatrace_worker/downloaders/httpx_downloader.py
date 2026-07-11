from __future__ import annotations

import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import urljoin

import httpx

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.downloaders.base import (
    BaseDownloadEngine,
    DownloadContext,
    DownloadEngineError,
    ProgressRateLimiter,
)
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected
from mediatrace_worker.security.redaction import redact_url

# Real media, not the small HTML/JSON caps used by http/fetch.py's bounded_fetch: a
# generous ceiling that only exists to reject an implausible/malicious declared size,
# not to constrain ordinary large media files.
_MAX_TOTAL_BYTES = 20 * 1024 * 1024 * 1024  # 20 GiB
_CHUNK_SIZE = 256 * 1024  # 256 KiB
_MAX_REDIRECTS = 5
_AUTH_EXPIRY_STATUS_CODES = frozenset({401, 403, 410})
_CONTENT_RANGE_RE = re.compile(r"^bytes (\d+)-(\d+)/(\d+|\*)$")


class HttpxDownloadEngine(BaseDownloadEngine):
    """Direct streamed HTTP(S) downloader with sidecar-metadata Range resume.

    Mirrors ``HlsAdapter``'s constructor-injection pattern (an ``httpx.AsyncClient``
    plus a ``NetworkTargetPolicy``) since this is the one download engine that speaks
    HTTP directly; yt-dlp/Streamlink/FFmpeg engines manage their own I/O instead.
    """

    engine_id = "Httpx"

    def __init__(self, client: httpx.AsyncClient, policy: NetworkTargetPolicy) -> None:
        self._client = client
        self._policy = policy

    async def execute(self, context: DownloadContext) -> AsyncIterator[AnalyzerEvidence]:
        output_path = context.output_path
        meta_path = _meta_path(output_path)
        request_headers_base = dict(context.headers) if context.headers else {}

        resume_meta: _ResumeMeta | None = None
        resume_from = 0
        if output_path.exists():
            try:
                existing_size = output_path.stat().st_size
            except OSError as exc:
                raise DownloadEngineError(
                    "DL-001", f"failed to stat existing partial file: {exc}", is_retryable=False
                ) from exc
            if existing_size > 0:
                candidate_meta = _read_resume_meta(meta_path)
                # A validator (etag or last-modified) is required to safely resume via
                # If-Range; without one, blindly sending Range risks silently splicing
                # together bytes from two different underlying resource versions.
                if candidate_meta is not None and (
                    candidate_meta.etag or candidate_meta.last_modified
                ):
                    resume_meta = candidate_meta
                    resume_from = existing_size
                else:
                    _cleanup_partial(output_path, meta_path)

        bytes_downloaded = resume_from
        started_at = time.monotonic()
        current_url = context.url
        redirect_count = 0
        rate_limiter = ProgressRateLimiter()

        while True:
            try:
                await self._policy.validate_url(current_url)
            except NetworkTargetRejected as exc:
                raise DownloadEngineError(
                    "DL-001",
                    f"network target rejected for {redact_url(current_url)}: {exc}",
                    is_retryable=False,
                ) from exc

            request_headers = dict(request_headers_base)
            if resume_meta is not None:
                request_headers["Range"] = f"bytes={resume_from}-"
                if resume_meta.etag:
                    request_headers["If-Range"] = resume_meta.etag
                elif resume_meta.last_modified:
                    request_headers["If-Range"] = resume_meta.last_modified

            try:
                async with self._client.stream(
                    "GET",
                    current_url,
                    headers=request_headers,
                    timeout=context.timeout_seconds,
                ) as response:
                    if response.is_redirect:
                        if redirect_count >= _MAX_REDIRECTS:
                            raise DownloadEngineError(
                                "DL-001", "too many redirects", is_retryable=False
                            )
                        location = response.headers.get("location")
                        if not location:
                            raise DownloadEngineError(
                                "DL-001",
                                "redirect response missing Location header",
                                is_retryable=False,
                            )
                        await response.aclose()
                        current_url = urljoin(current_url, location)
                        redirect_count += 1
                        continue

                    if response.status_code in _AUTH_EXPIRY_STATUS_CODES:
                        raise DownloadEngineError(
                            "DL-003",
                            f"signed resource expired or unauthorized (status "
                            f"{response.status_code})",
                            is_retryable=True,
                        )

                    total_bytes: int | None
                    if resume_meta is not None:
                        if response.status_code == 206:
                            parsed = _parse_content_range(response.headers.get("content-range"))
                            if parsed is None or parsed[0] != resume_from:
                                raise DownloadEngineError(
                                    "DL-002",
                                    "range resume response Content-Range is inconsistent "
                                    "with the requested range",
                                    is_retryable=False,
                                )
                            _, _, range_total = parsed
                            total_bytes = (
                                range_total if range_total is not None else resume_meta.total_bytes
                            )
                            _check_total_bytes_cap(total_bytes)
                        else:
                            # Server did not honor the conditional Range request (no Range
                            # support, or the underlying resource changed): resuming would
                            # risk silently corrupting the output, so restart from scratch.
                            await response.aclose()
                            _cleanup_partial(output_path, meta_path)
                            resume_meta = None
                            resume_from = 0
                            bytes_downloaded = 0
                            continue
                    else:
                        if response.status_code != 200:
                            raise DownloadEngineError(
                                "DL-001",
                                f"unexpected HTTP status {response.status_code} for "
                                f"{redact_url(current_url)}",
                                is_retryable=response.status_code >= 500,
                            )
                        total_bytes = _parse_content_length(response.headers.get("content-length"))
                        _check_total_bytes_cap(total_bytes)
                        _write_resume_meta(
                            meta_path,
                            etag=response.headers.get("etag"),
                            last_modified=response.headers.get("last-modified"),
                            total_bytes=total_bytes,
                        )

                    mode = "ab" if resume_meta is not None else "wb"
                    with output_path.open(mode) as fh:
                        async for chunk in response.aiter_bytes(_CHUNK_SIZE):
                            fh.write(chunk)
                            bytes_downloaded += len(chunk)
                            if bytes_downloaded > _MAX_TOTAL_BYTES:
                                raise DownloadEngineError(
                                    "HTTP-002",
                                    f"downloaded bytes exceeded the {_MAX_TOTAL_BYTES}-byte "
                                    "limit",
                                    is_retryable=False,
                                )
                            elapsed = time.monotonic() - started_at
                            if total_bytes is None and elapsed > context.timeout_seconds:
                                # No declared length means a malicious/broken server could
                                # stream forever; bound total elapsed time explicitly rather
                                # than relying on per-read timeouts alone.
                                raise DownloadEngineError(
                                    "HTTP-001",
                                    "download exceeded the wall-clock timeout with no "
                                    "declared content length",
                                    is_retryable=True,
                                )
                            if rate_limiter.should_emit():
                                rate = bytes_downloaded / elapsed if elapsed > 0 else None
                                yield self.progress_evidence(
                                    bytes_downloaded=bytes_downloaded,
                                    total_bytes=total_bytes,
                                    rate_per_second=rate,
                                )
                break
            except httpx.TimeoutException as exc:
                raise DownloadEngineError(
                    "HTTP-001",
                    f"download request timed out for {redact_url(current_url)}",
                    is_retryable=True,
                ) from exc
            except httpx.HTTPError as exc:
                raise DownloadEngineError(
                    "DL-001",
                    f"transport error ({type(exc).__name__}) for {redact_url(current_url)}",
                    is_retryable=True,
                ) from exc
            except OSError as exc:
                raise DownloadEngineError(
                    "DL-001", f"local file I/O error: {exc}", is_retryable=False
                ) from exc

        try:
            final_size = output_path.stat().st_size
        except OSError as exc:
            raise DownloadEngineError(
                "DL-001", f"failed to stat completed output file: {exc}", is_retryable=False
            ) from exc
        meta_path.unlink(missing_ok=True)
        yield self.completed_evidence(size_bytes=final_size)


@dataclass(frozen=True, slots=True)
class _ResumeMeta:
    etag: str | None
    last_modified: str | None
    total_bytes: int | None


def _meta_path(output_path: Path) -> Path:
    return output_path.with_name(output_path.name + ".meta.json")


def _read_resume_meta(meta_path: Path) -> _ResumeMeta | None:
    try:
        raw = meta_path.read_text(encoding="utf-8")
        data: Any = json.loads(raw)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    data_dict = cast("dict[str, Any]", data)
    etag = data_dict.get("etag")
    last_modified = data_dict.get("lastModified")
    total_bytes = data_dict.get("totalBytes")
    if etag is not None and not isinstance(etag, str):
        return None
    if last_modified is not None and not isinstance(last_modified, str):
        return None
    if total_bytes is not None and not isinstance(total_bytes, int):
        return None
    return _ResumeMeta(etag=etag, last_modified=last_modified, total_bytes=total_bytes)


def _write_resume_meta(
    meta_path: Path, *, etag: str | None, last_modified: str | None, total_bytes: int | None
) -> None:
    payload = {"etag": etag, "lastModified": last_modified, "totalBytes": total_bytes}
    meta_path.write_text(json.dumps(payload), encoding="utf-8")


def _cleanup_partial(output_path: Path, meta_path: Path) -> None:
    output_path.unlink(missing_ok=True)
    meta_path.unlink(missing_ok=True)


def _parse_content_length(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _parse_content_range(header: str | None) -> tuple[int, int, int | None] | None:
    if not header:
        return None
    match = _CONTENT_RANGE_RE.match(header.strip())
    if not match:
        return None
    start = int(match.group(1))
    end = int(match.group(2))
    total_raw = match.group(3)
    total = None if total_raw == "*" else int(total_raw)
    return start, end, total


def _check_total_bytes_cap(total_bytes: int | None) -> None:
    if total_bytes is not None and total_bytes > _MAX_TOTAL_BYTES:
        raise DownloadEngineError(
            "HTTP-002",
            f"declared size {total_bytes} exceeds the {_MAX_TOTAL_BYTES}-byte limit",
            is_retryable=False,
        )
