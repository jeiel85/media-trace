from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

import mediatrace_worker.downloaders.ffprobe_validate as ffprobe_validate_module
from mediatrace_worker.downloaders.base import DownloadEngineError
from mediatrace_worker.downloaders.ffprobe_validate import FfprobeSummary, validate_output
from mediatrace_worker.tooling.process_runner import ProcessResult, run_allowlisted_process


def _fake_locate_tool(name: str) -> Path:
    return Path(name)


def _realistic_ffprobe_payload(
    *, duration: str = "12.345000", streams: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {
        "streams": (
            streams
            if streams is not None
            else [
                {
                    "index": 0,
                    "codec_name": "h264",
                    "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
                    "codec_type": "video",
                    "width": 1280,
                    "height": 720,
                    "r_frame_rate": "30/1",
                },
                {
                    "index": 1,
                    "codec_name": "aac",
                    "codec_long_name": "AAC (Advanced Audio Coding)",
                    "codec_type": "audio",
                    "sample_rate": "44100",
                    "channels": 2,
                },
            ]
        ),
        "format": {
            "filename": "output.mp4",
            "nb_streams": 2,
            "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
            "duration": duration,
            "size": "1048576",
            "bit_rate": "679000",
        },
    }


async def _fake_run(
    executable: Path,
    arguments: tuple[str, ...],
    *,
    cwd: Path,
    environment: Any,
    timeout_seconds: float,
    exit_code: int = 0,
    payload: dict[str, Any] | None = None,
    stderr: bytes = b"",
) -> ProcessResult:
    del executable, arguments, cwd, environment, timeout_seconds
    stdout = json.dumps(payload).encode() if payload is not None else b""
    return ProcessResult(exit_code=exit_code, stdout=stdout, stderr=stderr)


@pytest.mark.asyncio
async def test_parses_valid_ffprobe_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _realistic_ffprobe_payload()

    async def fake_run(*args: Any, **kwargs: Any) -> ProcessResult:
        return await _fake_run(*args, payload=payload, **kwargs)

    monkeypatch.setattr(ffprobe_validate_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", _fake_locate_tool)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")

    summary = await validate_output(media_path, timeout_seconds=10)

    assert summary == FfprobeSummary(
        durationSeconds=12.345,
        streamCount=2,
        codecs=("h264", "aac"),
        container="mov,mp4,m4a,3gp,3g2,mj2",
    )


@pytest.mark.asyncio
async def test_protocol_whitelist_restricted_to_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _realistic_ffprobe_payload()
    captured: dict[str, Any] = {}

    async def fake_run(
        executable: Path,
        arguments: tuple[str, ...],
        *,
        cwd: Path,
        environment: Any,
        timeout_seconds: float,
    ) -> ProcessResult:
        captured["arguments"] = arguments
        return await _fake_run(
            executable,
            arguments,
            cwd=cwd,
            environment=environment,
            timeout_seconds=timeout_seconds,
            payload=payload,
        )

    monkeypatch.setattr(ffprobe_validate_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", _fake_locate_tool)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")
    await validate_output(media_path, timeout_seconds=10)

    arguments = captured["arguments"]
    index = arguments.index("-protocol_whitelist")
    assert arguments[index + 1] == "file"


@pytest.mark.asyncio
async def test_zero_streams_raises_media_002(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _realistic_ffprobe_payload(streams=[])

    async def fake_run(*args: Any, **kwargs: Any) -> ProcessResult:
        return await _fake_run(*args, payload=payload, **kwargs)

    monkeypatch.setattr(ffprobe_validate_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", _fake_locate_tool)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")

    with pytest.raises(DownloadEngineError) as excinfo:
        await validate_output(media_path, timeout_seconds=10)
    assert excinfo.value.code == "MEDIA-002"


@pytest.mark.asyncio
async def test_zero_duration_raises_media_002(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _realistic_ffprobe_payload(duration="0.000000")

    async def fake_run(*args: Any, **kwargs: Any) -> ProcessResult:
        return await _fake_run(*args, payload=payload, **kwargs)

    monkeypatch.setattr(ffprobe_validate_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", _fake_locate_tool)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")

    with pytest.raises(DownloadEngineError) as excinfo:
        await validate_output(media_path, timeout_seconds=10)
    assert excinfo.value.code == "MEDIA-002"


@pytest.mark.asyncio
async def test_missing_duration_raises_media_002(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _realistic_ffprobe_payload()
    del payload["format"]["duration"]

    async def fake_run(*args: Any, **kwargs: Any) -> ProcessResult:
        return await _fake_run(*args, payload=payload, **kwargs)

    monkeypatch.setattr(ffprobe_validate_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", _fake_locate_tool)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")

    with pytest.raises(DownloadEngineError) as excinfo:
        await validate_output(media_path, timeout_seconds=10)
    assert excinfo.value.code == "MEDIA-002"


@pytest.mark.asyncio
async def test_nonzero_exit_raises_media_002(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_run(*args: Any, **kwargs: Any) -> ProcessResult:
        return await _fake_run(*args, exit_code=1, stderr=b"Invalid data found", **kwargs)

    monkeypatch.setattr(ffprobe_validate_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", _fake_locate_tool)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")

    with pytest.raises(DownloadEngineError) as excinfo:
        await validate_output(media_path, timeout_seconds=10)
    assert excinfo.value.code == "MEDIA-002"


@pytest.mark.asyncio
async def test_invalid_json_raises_media_002(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_run(
        executable: Path,
        arguments: tuple[str, ...],
        *,
        cwd: Path,
        environment: Any,
        timeout_seconds: float,
    ) -> ProcessResult:
        del executable, arguments, cwd, environment, timeout_seconds
        return ProcessResult(exit_code=0, stdout=b"not json", stderr=b"")

    monkeypatch.setattr(ffprobe_validate_module, "run_allowlisted_process", fake_run)
    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", _fake_locate_tool)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")

    with pytest.raises(DownloadEngineError) as excinfo:
        await validate_output(media_path, timeout_seconds=10)
    assert excinfo.value.code == "MEDIA-002"


@pytest.mark.asyncio
async def test_missing_ffprobe_raises_tool_001(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_locate(name: str) -> Path:
        raise DownloadEngineError(
            "TOOL-001", f"required external tool not found on PATH: {name}"
        )

    monkeypatch.setattr(ffprobe_validate_module, "locate_tool", fake_locate)

    media_path = tmp_path / "output.mp4"
    media_path.write_bytes(b"fake-media")

    with pytest.raises(DownloadEngineError) as excinfo:
        await validate_output(media_path, timeout_seconds=10)
    assert excinfo.value.code == "TOOL-001"


@pytest.mark.asyncio
async def test_real_ffmpeg_ffprobe_smoke(tmp_path: Path) -> None:
    """Optional bonus coverage: exercises the real binaries when present on PATH.

    Generates a tiny synthetic silent-audio fixture with ffmpeg itself, then runs the
    unmocked validate_output() against it. Skipped (inconclusive) when ffmpeg/ffprobe
    are not installed in the current environment, mirroring how real-worker
    integration tests elsewhere in this repo skip when the real binary is absent.
    """
    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    if ffmpeg_path is None or ffprobe_path is None:
        pytest.skip("ffmpeg/ffprobe not found on PATH - real-binary smoke test skipped")

    from mediatrace_worker.tooling.process_runner import build_minimal_tool_environment

    fixture_path = tmp_path / "silence.m4a"
    generate_result = await run_allowlisted_process(
        Path(ffmpeg_path),
        (
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=mono:sample_rate=8000",
            "-t",
            "1",
            "-c:a",
            "aac",
            "-y",
            str(fixture_path),
        ),
        cwd=tmp_path,
        environment=build_minimal_tool_environment(),
        timeout_seconds=30,
    )
    assert generate_result.exit_code == 0, generate_result.stderr.decode(errors="replace")
    assert fixture_path.exists()

    summary = await validate_output(fixture_path, timeout_seconds=30)

    assert summary.streamCount == 1
    assert summary.durationSeconds is not None and summary.durationSeconds > 0
    assert "aac" in summary.codecs
