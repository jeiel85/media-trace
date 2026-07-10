from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from mediatrace_worker.downloaders.base import DownloadEngineError
from mediatrace_worker.tooling.ffmpeg_policy import build_protocol_whitelist, locate_tool
from mediatrace_worker.tooling.process_runner import (
    ProcessOutputLimitExceeded,
    build_minimal_tool_environment,
    run_allowlisted_process,
)

_STDERR_BOUND_CHARS = 4096


@dataclass(frozen=True, slots=True)
class FfprobeSummary:
    """Parsed summary of an ``ffprobe -show_format -show_streams`` JSON payload."""

    durationSeconds: float | None
    streamCount: int
    codecs: tuple[str, ...]
    container: str | None


async def validate_output(path: Path, *, timeout_seconds: float) -> FfprobeSummary:
    """Runs ffprobe against a worker-produced local file and validates it is playable media.

    Shared post-download validation step (07-download-pipeline.md section 8) - every
    download engine's output can be checked with this before reporting completion.
    Raises :class:`DownloadEngineError` with code ``MEDIA-002`` if ffprobe fails, times
    out, or the file has zero streams or zero/missing duration.
    """
    executable = locate_tool("ffprobe")
    # `path` is always a worker/host-created local file (never an externally supplied
    # URL) - restrict ffprobe to the "file" protocol only, so nothing embedded inside
    # the media/manifest content itself (e.g. a downloaded HLS playlist referencing
    # another URL) can make ffprobe reach out over the network (ADR 0015).
    arguments = (
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-protocol_whitelist",
        build_protocol_whitelist([], include_host_local_file=True),
        str(path),
    )
    try:
        result = await run_allowlisted_process(
            executable,
            arguments,
            cwd=path.parent,
            environment=build_minimal_tool_environment(),
            timeout_seconds=timeout_seconds,
        )
    except TimeoutError as exc:
        raise DownloadEngineError("MEDIA-002", "ffprobe validation timed out") from exc
    except ProcessOutputLimitExceeded as exc:
        raise DownloadEngineError(
            "MEDIA-002", f"ffprobe output exceeded configured limit: {exc}"
        ) from exc

    if result.exit_code != 0:
        stderr_text = result.stderr.decode("utf-8", errors="replace")[:_STDERR_BOUND_CHARS]
        raise DownloadEngineError(
            "MEDIA-002", f"ffprobe exited with code {result.exit_code}: {stderr_text}"
        )

    try:
        payload = cast("dict[str, Any]", json.loads(result.stdout))
    except json.JSONDecodeError as exc:
        raise DownloadEngineError("MEDIA-002", "ffprobe produced invalid JSON output") from exc

    streams_raw = cast("list[dict[str, Any]]", payload.get("streams") or [])
    format_info = cast("dict[str, Any]", payload.get("format") or {})

    stream_count = len(streams_raw)
    if stream_count == 0:
        raise DownloadEngineError("MEDIA-002", "ffprobe reported zero streams")

    duration_raw = format_info.get("duration")
    duration_seconds: float | None
    try:
        duration_seconds = float(duration_raw) if duration_raw is not None else None
    except (TypeError, ValueError) as exc:
        raise DownloadEngineError("MEDIA-002", "ffprobe reported a non-numeric duration") from exc
    if not duration_seconds or duration_seconds <= 0:
        raise DownloadEngineError("MEDIA-002", "ffprobe reported zero or missing duration")

    codecs = tuple(
        codec_name
        for stream in streams_raw
        if isinstance(codec_name := stream.get("codec_name"), str) and codec_name
    )
    container_raw = format_info.get("format_name")
    container = container_raw if isinstance(container_raw, str) and container_raw else None

    return FfprobeSummary(
        durationSeconds=duration_seconds,
        streamCount=stream_count,
        codecs=codecs,
        container=container,
    )
