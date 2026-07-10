from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.downloaders.base import DownloadContext, DownloadEngineError
from mediatrace_worker.downloaders.httpx_downloader import HttpxDownloadEngine
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.security.network_policy import NetworkTargetPolicy


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _policy(*hosts: str) -> NetworkTargetPolicy:
    return NetworkTargetPolicy(approved_hosts=frozenset(hosts))


def _context(
    tmp_path: Path,
    *,
    url: str = "https://media.example/video.mp4",
    headers: dict[str, str] | None = None,
    timeout_seconds: int = 5,
) -> DownloadContext:
    return DownloadContext(
        operation_id="op-1",
        job_directory=tmp_path,
        temporary_relative_file_name="video.mp4.part",
        url=url,
        format_selector=None,
        headers=headers or {},
        timeout_seconds=timeout_seconds,
    )


def _meta_path_for(output_path: Path) -> Path:
    return output_path.with_name(output_path.name + ".meta.json")


async def _run(engine: HttpxDownloadEngine, context: DownloadContext) -> list[AnalyzerEvidence]:
    events: list[AnalyzerEvidence] = []
    async for evidence in engine.execute(context):
        events.append(evidence)
    return events


@pytest.mark.asyncio
async def test_full_download_happy_path_writes_exact_bytes_and_completes(
    tmp_path: Path,
) -> None:
    body = b"the quick brown fox jumps over the lazy dog " * 200
    context = _context(tmp_path)

    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/video.mp4").mock(
            return_value=httpx.Response(
                200,
                headers={
                    "content-type": "video/mp4",
                    "content-length": str(len(body)),
                    "etag": '"v1"',
                },
                content=body,
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            engine = HttpxDownloadEngine(client, _policy("media.example"))
            events = await _run(engine, context)

    assert context.output_path.read_bytes() == body
    assert not _meta_path_for(context.output_path).exists()

    assert events, "expected at least one evidence event"
    completed = events[-1]
    assert completed.kind == "download.completed"
    assert completed.fields["sizeBytes"] == len(body)
    progress_events = events[:-1]
    assert progress_events, "expected at least one progress event before completion"
    for progress in progress_events:
        assert progress.kind == "download.progress"
        assert progress.fields["totalBytes"] == len(body)
    assert progress_events[-1].fields["bytesDownloaded"] == len(body)


@pytest.mark.asyncio
async def test_resume_continues_partial_download_byte_for_byte(tmp_path: Path) -> None:
    full_content = bytes(range(256)) * 40  # 10240 distinctive bytes
    split_at = 4096
    context = _context(tmp_path)

    context.output_path.write_bytes(full_content[:split_at])
    _meta_path_for(context.output_path).write_text(
        json.dumps({"etag": '"abc123"', "lastModified": None, "totalBytes": len(full_content)}),
        encoding="utf-8",
    )

    seen_headers: list[httpx.Headers] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers)
        remainder = full_content[split_at:]
        return httpx.Response(
            206,
            headers={
                "content-range": f"bytes {split_at}-{len(full_content) - 1}/{len(full_content)}",
                "content-length": str(len(remainder)),
                "etag": '"abc123"',
            },
            content=remainder,
        )

    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/video.mp4").mock(side_effect=_handler)
        async with create_http_client(timeout_seconds=5) as client:
            engine = HttpxDownloadEngine(client, _policy("media.example"))
            events = await _run(engine, context)

    assert len(seen_headers) == 1
    assert seen_headers[0]["range"] == f"bytes={split_at}-"
    assert seen_headers[0]["if-range"] == '"abc123"'

    assert context.output_path.read_bytes() == full_content
    assert not _meta_path_for(context.output_path).exists()
    completed = events[-1]
    assert completed.kind == "download.completed"
    assert completed.fields["sizeBytes"] == len(full_content)


@pytest.mark.asyncio
async def test_resume_falls_back_to_restart_when_server_ignores_range(tmp_path: Path) -> None:
    stale_partial = b"STALE-PARTIAL-DATA-FROM-A-PREVIOUS-ATTEMPT"
    fresh_full_content = b"brand new content served from scratch, unrelated to the stale part" * 10
    context = _context(tmp_path)

    context.output_path.write_bytes(stale_partial)
    _meta_path_for(context.output_path).write_text(
        json.dumps({"etag": '"stale-etag"', "lastModified": None, "totalBytes": 99999}),
        encoding="utf-8",
    )

    call_count = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        # Server does not support Range: always returns a full 200 response,
        # regardless of any Range/If-Range headers sent.
        return httpx.Response(
            200,
            headers={
                "content-length": str(len(fresh_full_content)),
                "etag": '"fresh-etag"',
            },
            content=fresh_full_content,
        )

    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/video.mp4").mock(side_effect=_handler)
        async with create_http_client(timeout_seconds=5) as client:
            engine = HttpxDownloadEngine(client, _policy("media.example"))
            events = await _run(engine, context)

    assert call_count == 2  # one rejected resume attempt, one full restart
    assert context.output_path.read_bytes() == fresh_full_content
    assert not _meta_path_for(context.output_path).exists()
    completed = events[-1]
    assert completed.kind == "download.completed"
    assert completed.fields["sizeBytes"] == len(fresh_full_content)


@pytest.mark.asyncio
async def test_resume_inconsistent_content_range_raises_dl002(tmp_path: Path) -> None:
    context = _context(tmp_path)
    context.output_path.write_bytes(b"x" * 100)
    _meta_path_for(context.output_path).write_text(
        json.dumps({"etag": '"abc"', "lastModified": None, "totalBytes": 500}),
        encoding="utf-8",
    )

    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/video.mp4").mock(
            return_value=httpx.Response(
                206,
                headers={
                    # Inconsistent: engine requested bytes=100- but server claims 0-49/500.
                    "content-range": "bytes 0-49/500",
                    "content-length": "50",
                },
                content=b"y" * 50,
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            engine = HttpxDownloadEngine(client, _policy("media.example"))
            with pytest.raises(DownloadEngineError) as exc_info:
                await _run(engine, context)

    assert exc_info.value.code == "DL-002"


@pytest.mark.asyncio
async def test_status_403_raises_dl003_and_is_retryable(tmp_path: Path) -> None:
    context = _context(tmp_path)

    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/video.mp4").mock(return_value=httpx.Response(403))
        async with create_http_client(timeout_seconds=5) as client:
            engine = HttpxDownloadEngine(client, _policy("media.example"))
            with pytest.raises(DownloadEngineError) as exc_info:
                await _run(engine, context)

    assert exc_info.value.code == "DL-003"
    assert exc_info.value.is_retryable is True
    assert not context.output_path.exists()


@pytest.mark.asyncio
async def test_network_target_rejected_maps_to_dl001(tmp_path: Path) -> None:
    context = _context(tmp_path, url="https://untrusted.example/video.mp4")

    with respx.mock(assert_all_called=False):
        async with create_http_client(timeout_seconds=5) as client:
            engine = HttpxDownloadEngine(client, _policy("media.example"))
            with pytest.raises(DownloadEngineError) as exc_info:
                await _run(engine, context)

    assert exc_info.value.code == "DL-001"
