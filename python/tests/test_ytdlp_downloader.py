from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from yt_dlp.utils import DownloadError

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.downloaders.base import (
    DownloadContext,
    DownloadEngineError,
    ProgressRateLimiter,
)
from mediatrace_worker.downloaders.ytdlp_downloader import YtDlpDownloadEngine
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

PAGE_URL = "https://example.com/watch?v=secret-token-abc123"


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _policy(*hosts: str) -> NetworkTargetPolicy:
    return NetworkTargetPolicy(approved_hosts=frozenset(hosts))


def _make_context(
    tmp_path: Path,
    *,
    format_selector: str | None = "137+140",
    headers: dict[str, str] | None = None,
    url: str = PAGE_URL,
) -> DownloadContext:
    return DownloadContext(
        operation_id="op-1",
        job_directory=tmp_path,
        temporary_relative_file_name="output.mp4",
        url=url,
        format_selector=format_selector,
        headers=headers or {},
        timeout_seconds=30,
    )


class _StubYoutubeDL:
    """Minimal stand-in for yt_dlp.YoutubeDL used to unit-test the wrapper.

    Captures the options dict it was constructed with (so tests can assert on
    format/outtmpl/http_headers wiring) and lets each test control what
    download() does (fire progress hooks, write a file, raise).
    """

    last_options: dict[str, Any] | None = None

    def __init__(self, options: dict[str, Any]) -> None:
        self.options = options
        _StubYoutubeDL.last_options = options

    def __enter__(self) -> _StubYoutubeDL:
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False

    def download(self, urls: list[str]) -> None:  # pragma: no cover - overridden per test
        raise NotImplementedError


class TestBuildOptions:
    def test_format_outtmpl_and_headers_are_wired(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path, headers={"Authorization": "Bearer secret"})

        options = engine._build_options(context)  # pyright: ignore[reportPrivateUsage]

        assert options["format"] == "137+140"
        assert options["outtmpl"] == str(context.output_path)
        assert options["http_headers"] == {"Authorization": "Bearer secret"}
        assert options["skip_download"] is False
        assert options["noplaylist"] is True
        assert options["quiet"] is True

    def test_empty_headers_are_omitted(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path, headers={})

        options = engine._build_options(context)  # pyright: ignore[reportPrivateUsage]

        assert "http_headers" not in options


class TestMissingFormatSelector:
    @pytest.mark.asyncio()
    async def test_none_format_selector_raises_dl_001(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path, format_selector=None)

        with pytest.raises(DownloadEngineError) as exc_info:
            async for _ in engine.execute(context):
                pass

        assert exc_info.value.code == "DL-001"
        assert exc_info.value.is_retryable is False


class TestExecuteHappyPath:
    @pytest.mark.asyncio()
    async def test_progress_hooks_bridge_to_progress_evidence_then_completed(
        self, tmp_path: Path
    ) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path)

        class RecordingYoutubeDL(_StubYoutubeDL):
            def download(self, urls: list[str]) -> None:
                assert urls == [context.url]
                for hook in self.options["progress_hooks"]:
                    hook(
                        {
                            "status": "downloading",
                            "downloaded_bytes": 50,
                            "total_bytes": 200,
                            "speed": 12.5,
                        }
                    )
                    hook(
                        {
                            "status": "downloading",
                            "downloaded_bytes": 200,
                            "total_bytes": 200,
                            "speed": 20.0,
                        }
                    )
                    # "finished" fires per-component (e.g. once for video, once for
                    # audio, before muxing) and must not be treated as progress or
                    # as the terminal signal.
                    hook({"status": "finished", "downloaded_bytes": 200, "total_bytes": 200})
                context.output_path.write_bytes(b"0123456789")

        # Rate-limiter bypassed here (always-emit) - this test's purpose is to prove
        # yt-dlp progress hooks map to progress_evidence correctly, not to test the
        # 10 Hz backpressure coalescing itself (29-ipc-protocol.md section 9).
        with (
            patch(
                "mediatrace_worker.downloaders.ytdlp_downloader.yt_dlp.YoutubeDL",
                new=RecordingYoutubeDL,
            ),
            patch.object(ProgressRateLimiter, "should_emit", return_value=True),
        ):
            events = [e async for e in engine.execute(context)]

        progress_events = [e for e in events if e.kind == "download.progress"]
        completed_events = [e for e in events if e.kind == "download.completed"]

        assert len(progress_events) == 2
        assert progress_events[0].fields == {
            "bytesDownloaded": 50,
            "totalBytes": 200,
            "ratePerSecond": 12.5,
        }
        assert progress_events[1].fields == {
            "bytesDownloaded": 200,
            "totalBytes": 200,
            "ratePerSecond": 20.0,
        }

        assert len(completed_events) == 1
        assert events[-1] is completed_events[0]
        assert completed_events[0].fields["sizeBytes"] == 10  # len(b"0123456789")

    @pytest.mark.asyncio()
    async def test_rapid_progress_hooks_are_coalesced(self, tmp_path: Path) -> None:
        # 29-ipc-protocol.md section 9: "coalesce byte/rate/ETA progress to at most
        # 10 Hz". yt-dlp's real progress hook fires far more often than that on a fast
        # connection; these hooks fire with no real delay between them, so at most one
        # progress tick should survive the rate limiter.
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path)

        class RapidYoutubeDL(_StubYoutubeDL):
            def download(self, urls: list[str]) -> None:
                for hook in self.options["progress_hooks"]:
                    for i in range(1, 51):
                        hook(
                            {
                                "status": "downloading",
                                "downloaded_bytes": i,
                                "total_bytes": 50,
                                "speed": 1.0,
                            }
                        )
                context.output_path.write_bytes(b"x" * 50)

        with patch(
            "mediatrace_worker.downloaders.ytdlp_downloader.yt_dlp.YoutubeDL",
            new=RapidYoutubeDL,
        ):
            events = [e async for e in engine.execute(context)]

        progress_events = [e for e in events if e.kind == "download.progress"]
        completed_events = [e for e in events if e.kind == "download.completed"]
        assert len(progress_events) < 50
        assert len(completed_events) == 1
        assert completed_events[0].fields["sizeBytes"] == 50

    @pytest.mark.asyncio()
    async def test_total_bytes_falls_back_to_estimate(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path)

        class EstimateYoutubeDL(_StubYoutubeDL):
            def download(self, urls: list[str]) -> None:
                for hook in self.options["progress_hooks"]:
                    hook(
                        {
                            "status": "downloading",
                            "downloaded_bytes": 10,
                            "total_bytes": None,
                            "total_bytes_estimate": 99,
                            "speed": None,
                        }
                    )
                context.output_path.write_bytes(b"x")

        with patch(
            "mediatrace_worker.downloaders.ytdlp_downloader.yt_dlp.YoutubeDL",
            new=EstimateYoutubeDL,
        ):
            events = [e async for e in engine.execute(context)]

        progress_events = [e for e in events if e.kind == "download.progress"]
        assert progress_events[0].fields == {
            "bytesDownloaded": 10,
            "totalBytes": 99,
            "ratePerSecond": None,
        }


class TestExecuteErrors:
    @pytest.mark.asyncio()
    async def test_download_error_maps_to_ext_001(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path)

        class RecoverableFailureYoutubeDL(_StubYoutubeDL):
            def download(self, urls: list[str]) -> None:
                raise DownloadError(f"ERROR: {context.url}: Unable to download webpage: timed out")

        with (
            patch(
                "mediatrace_worker.downloaders.ytdlp_downloader.yt_dlp.YoutubeDL",
                new=RecoverableFailureYoutubeDL,
            ),
            pytest.raises(DownloadEngineError) as exc_info,
        ):
            async for _ in engine.execute(context):
                pass

        assert exc_info.value.code == "EXT-001"
        assert exc_info.value.is_retryable is True
        # The raw page URL must never leak into the error message.
        assert context.url not in str(exc_info.value)
        assert "secret-token-abc123" not in str(exc_info.value)

    @pytest.mark.asyncio()
    async def test_download_error_with_expiry_language_maps_to_dl_003(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path)

        class ExpiredYoutubeDL(_StubYoutubeDL):
            def download(self, urls: list[str]) -> None:
                raise DownloadError("HTTP Error 403: Forbidden")

        with (
            patch(
                "mediatrace_worker.downloaders.ytdlp_downloader.yt_dlp.YoutubeDL",
                new=ExpiredYoutubeDL,
            ),
            pytest.raises(DownloadEngineError) as exc_info,
        ):
            async for _ in engine.execute(context):
                pass

        assert exc_info.value.code == "DL-003"
        assert exc_info.value.is_retryable is True

    @pytest.mark.asyncio()
    async def test_generic_exception_maps_to_dl_001(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path)

        class BrokenYoutubeDL(_StubYoutubeDL):
            def download(self, urls: list[str]) -> None:
                raise RuntimeError("unexpected boom")

        with (
            patch(
                "mediatrace_worker.downloaders.ytdlp_downloader.yt_dlp.YoutubeDL",
                new=BrokenYoutubeDL,
            ),
            pytest.raises(DownloadEngineError) as exc_info,
        ):
            async for _ in engine.execute(context):
                pass

        assert exc_info.value.code == "DL-001"

    @pytest.mark.asyncio()
    async def test_missing_output_file_after_success_raises_dl_001(self, tmp_path: Path) -> None:
        engine = YtDlpDownloadEngine(_policy("example.com"))
        context = _make_context(tmp_path)

        class NoOutputYoutubeDL(_StubYoutubeDL):
            def download(self, urls: list[str]) -> None:
                # Reports success but never actually writes the output file.
                return None

        with (
            patch(
                "mediatrace_worker.downloaders.ytdlp_downloader.yt_dlp.YoutubeDL",
                new=NoOutputYoutubeDL,
            ),
            pytest.raises(DownloadEngineError) as exc_info,
        ):
            async for _ in engine.execute(context):
                pass

        assert exc_info.value.code == "DL-001"


class TestEngineId:
    def test_engine_id(self) -> None:
        assert YtDlpDownloadEngine.engine_id == "YtDlp"
