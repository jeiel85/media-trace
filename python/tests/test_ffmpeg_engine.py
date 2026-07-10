from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import mediatrace_worker.downloaders.ffmpeg_engine as ffmpeg_engine_module
from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.downloaders.base import DownloadContext, DownloadEngineError
from mediatrace_worker.downloaders.ffmpeg_engine import FfmpegDownloadEngine
from mediatrace_worker.downloaders.ffprobe_validate import FfprobeSummary
from mediatrace_worker.tooling.process_runner import ProcessResult


def _fake_locate_tool(name: str) -> Path:
    return Path(name)


def _context(
    tmp_path: Path,
    *,
    url: str = "https://cdn.example.com/video/index.m3u8",
    headers: dict[str, str] | None = None,
    timeout_seconds: int = 30,
) -> DownloadContext:
    return DownloadContext(
        operation_id="op-1",
        job_directory=tmp_path,
        temporary_relative_file_name="output.mp4",
        url=url,
        format_selector=None,
        headers=headers or {},
        timeout_seconds=timeout_seconds,
    )


async def _fake_validate_output(path: Path, *, timeout_seconds: float) -> FfprobeSummary:
    del path, timeout_seconds
    return FfprobeSummary(
        durationSeconds=12.5,
        streamCount=2,
        codecs=("h264", "aac"),
        container="mov,mp4,m4a,3gp,3g2,mj2",
    )


async def _collect(
    engine: FfmpegDownloadEngine, context: DownloadContext
) -> list[AnalyzerEvidence]:
    return [event async for event in engine.execute(context)]


@pytest.mark.asyncio
async def test_protocol_whitelist_scoped_to_url_scheme(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _context(tmp_path, url="https://cdn.example.com/video/index.m3u8")
    captured: dict[str, Any] = {}

    async def fake_run(
        executable: Path,
        arguments: tuple[str, ...],
        *,
        cwd: Path,
        environment: Any,
        timeout_seconds: float,
    ) -> ProcessResult:
        del executable, cwd, environment, timeout_seconds
        captured["arguments"] = arguments
        context.output_path.write_bytes(b"fake-media")
        return ProcessResult(exit_code=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(ffmpeg_engine_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffmpeg_engine_module, "locate_tool", _fake_locate_tool)
    monkeypatch.setattr(ffmpeg_engine_module, "validate_output", _fake_validate_output)

    events = await _collect(FfmpegDownloadEngine(), context)

    arguments = captured["arguments"]
    index = arguments.index("-protocol_whitelist")
    whitelist = set(arguments[index + 1].split(","))
    # Scoped to exactly the https transport chain - never a broader surface.
    assert whitelist == {"https", "tcp", "tls"}
    assert whitelist.isdisjoint({"file", "pipe", "concat", "concatf", "data", "subfile"})
    assert events[-1].kind == "download.completed"
    assert events[-1].fields["sizeBytes"] == len(b"fake-media")
    assert events[-1].fields["streamCount"] == 2
    assert events[-1].fields["codecs"] == ["h264", "aac"]


@pytest.mark.asyncio
async def test_forbidden_protocol_rejected_before_any_process_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launched = False

    async def fake_run(*args: Any, **kwargs: Any) -> ProcessResult:
        nonlocal launched
        launched = True
        del args, kwargs
        return ProcessResult(exit_code=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(ffmpeg_engine_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffmpeg_engine_module, "locate_tool", _fake_locate_tool)

    context = _context(tmp_path, url="concat:part1.ts|part2.ts")
    with pytest.raises(DownloadEngineError) as excinfo:
        await _collect(FfmpegDownloadEngine(), context)

    assert excinfo.value.code == "DL-001"
    assert not launched


@pytest.mark.asyncio
async def test_missing_ffmpeg_raises_tool_001(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_locate(name: str) -> Path:
        raise DownloadEngineError(
            "TOOL-001", f"required external tool not found on PATH: {name}"
        )

    monkeypatch.setattr(ffmpeg_engine_module, "locate_tool", fake_locate)

    context = _context(tmp_path)
    with pytest.raises(DownloadEngineError) as excinfo:
        await _collect(FfmpegDownloadEngine(), context)

    assert excinfo.value.code == "TOOL-001"


@pytest.mark.asyncio
async def test_nonzero_exit_raises_media_001_with_url_redacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _context(tmp_path, url="https://cdn.example.com/secret/video/index.m3u8")

    async def fake_run(
        executable: Path,
        arguments: tuple[str, ...],
        *,
        cwd: Path,
        environment: Any,
        timeout_seconds: float,
    ) -> ProcessResult:
        del executable, arguments, cwd, environment, timeout_seconds
        stderr = f"Error opening input {context.url}: Server returned 404".encode()
        return ProcessResult(exit_code=1, stdout=b"", stderr=stderr)

    monkeypatch.setattr(ffmpeg_engine_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffmpeg_engine_module, "locate_tool", _fake_locate_tool)

    with pytest.raises(DownloadEngineError) as excinfo:
        await _collect(FfmpegDownloadEngine(), context)

    assert excinfo.value.code == "MEDIA-001"
    assert context.url not in str(excinfo.value)
    assert "secret" not in str(excinfo.value)


@pytest.mark.asyncio
async def test_headers_passed_through_in_ffmpeg_header_option_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _context(
        tmp_path,
        headers={"Authorization": "Bearer secret-token", "X-Custom": "value"},
    )
    captured: dict[str, Any] = {}

    async def fake_run(
        executable: Path,
        arguments: tuple[str, ...],
        *,
        cwd: Path,
        environment: Any,
        timeout_seconds: float,
    ) -> ProcessResult:
        del executable, cwd, environment, timeout_seconds
        captured["arguments"] = arguments
        context.output_path.write_bytes(b"data")
        return ProcessResult(exit_code=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(ffmpeg_engine_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffmpeg_engine_module, "locate_tool", _fake_locate_tool)
    monkeypatch.setattr(ffmpeg_engine_module, "validate_output", _fake_validate_output)

    await _collect(FfmpegDownloadEngine(), context)

    arguments = captured["arguments"]
    index = arguments.index("-headers")
    header_value = arguments[index + 1]
    assert header_value == "Authorization: Bearer secret-token\r\nX-Custom: value\r\n"


@pytest.mark.asyncio
async def test_no_headers_option_when_headers_are_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _context(tmp_path, headers={})
    captured: dict[str, Any] = {}

    async def fake_run(
        executable: Path,
        arguments: tuple[str, ...],
        *,
        cwd: Path,
        environment: Any,
        timeout_seconds: float,
    ) -> ProcessResult:
        del executable, cwd, environment, timeout_seconds
        captured["arguments"] = arguments
        context.output_path.write_bytes(b"data")
        return ProcessResult(exit_code=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(ffmpeg_engine_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffmpeg_engine_module, "locate_tool", _fake_locate_tool)
    monkeypatch.setattr(ffmpeg_engine_module, "validate_output", _fake_validate_output)

    await _collect(FfmpegDownloadEngine(), context)

    assert "-headers" not in captured["arguments"]


@pytest.mark.asyncio
async def test_media_002_from_ffprobe_validation_propagates_uncaught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _context(tmp_path)

    async def fake_run(
        executable: Path,
        arguments: tuple[str, ...],
        *,
        cwd: Path,
        environment: Any,
        timeout_seconds: float,
    ) -> ProcessResult:
        del executable, arguments, cwd, environment, timeout_seconds
        context.output_path.write_bytes(b"data")
        return ProcessResult(exit_code=0, stdout=b"", stderr=b"")

    async def fake_validate_output_failing(path: Path, *, timeout_seconds: float) -> FfprobeSummary:
        del path, timeout_seconds
        raise DownloadEngineError("MEDIA-002", "ffprobe reported zero streams")

    monkeypatch.setattr(ffmpeg_engine_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffmpeg_engine_module, "locate_tool", _fake_locate_tool)
    monkeypatch.setattr(ffmpeg_engine_module, "validate_output", fake_validate_output_failing)

    with pytest.raises(DownloadEngineError) as excinfo:
        await _collect(FfmpegDownloadEngine(), context)

    assert excinfo.value.code == "MEDIA-002"
