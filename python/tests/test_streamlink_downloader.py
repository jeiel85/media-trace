from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.downloaders.base import (
    DownloadContext,
    DownloadEngineError,
    ProgressRateLimiter,
)
from mediatrace_worker.downloaders.streamlink_downloader import StreamlinkDownloadEngine
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

_PATCH_TARGET = "mediatrace_worker.downloaders.streamlink_downloader.streamlink.Streamlink"


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _policy(*hosts: str) -> NetworkTargetPolicy:
    return NetworkTargetPolicy(approved_hosts=frozenset(hosts))


class FakeStreamIO:
    """Minimal stand-in for streamlink's StreamIO: a blocking, chunked reader."""

    def __init__(self, chunks: list[bytes], *, block_seconds: float = 0.0) -> None:
        self._chunks = list(chunks)
        self._block_seconds = block_seconds
        self.closed = False

    def read(self, _size: int) -> bytes:
        if self._chunks:
            return self._chunks.pop(0)
        if self._block_seconds:
            # Simulates a live source that would still yield more data - the engine's
            # own wall-clock timeout is what's expected to cut this off, not EOF.
            time.sleep(self._block_seconds)
        return b""

    def close(self) -> None:
        self.closed = True


class FakeStream:
    """Minimal stand-in for a streamlink.stream.stream.Stream: only open() matters."""

    def __init__(self, stream_io: FakeStreamIO) -> None:
        self._stream_io = stream_io

    def open(self) -> FakeStreamIO:
        return self._stream_io


def _make_context(
    tmp_path: Path,
    *,
    timeout_seconds: int = 30,
    format_selector: str | None = None,
    file_name: str = "recording.ts",
) -> DownloadContext:
    return DownloadContext(
        operation_id="op-test",
        job_directory=tmp_path,
        temporary_relative_file_name=file_name,
        url="https://example.com/live/stream",
        format_selector=format_selector,
        headers={},
        timeout_seconds=timeout_seconds,
    )


def _mock_session(streams: dict[str, FakeStream]) -> MagicMock:
    session = MagicMock()
    session.streams.return_value = streams
    return session


class TestStreamlinkDownloadEngine:
    @pytest.fixture()
    def engine(self) -> StreamlinkDownloadEngine:
        return StreamlinkDownloadEngine(_policy("example.com"))

    def test_engine_id(self, engine: StreamlinkDownloadEngine) -> None:
        assert engine.engine_id == "Streamlink"

    @pytest.mark.asyncio()
    async def test_happy_path_writes_exact_bytes_and_completes(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = _make_context(tmp_path)
        fake_io = FakeStreamIO([b"hello ", b"world"])
        session = _mock_session({"best": FakeStream(fake_io)})

        with patch(_PATCH_TARGET, return_value=session):
            evidence_list = [e async for e in engine.execute(context)]

        assert context.output_path.read_bytes() == b"hello world"
        assert fake_io.closed is True
        assert evidence_list[-1].kind == "download.completed"
        assert evidence_list[-1].fields["sizeBytes"] == 11

    @pytest.mark.asyncio()
    async def test_headers_are_forwarded_to_the_session(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = DownloadContext(
            operation_id="op-test",
            job_directory=tmp_path,
            temporary_relative_file_name="recording.ts",
            url="https://example.com/live/stream",
            format_selector=None,
            headers={"Authorization": "Bearer secret-token"},
            timeout_seconds=30,
        )
        fake_io = FakeStreamIO([b"x"])
        session = _mock_session({"best": FakeStream(fake_io)})

        with patch(_PATCH_TARGET, return_value=session):
            [e async for e in engine.execute(context)]

        session.http.headers.update.assert_called_once_with(
            {"Authorization": "Bearer secret-token"}
        )

    @pytest.mark.asyncio()
    async def test_progress_evidence_running_totals(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = _make_context(tmp_path)
        fake_io = FakeStreamIO([b"aaaa", b"bbbbbb", b"c"])
        session = _mock_session({"best": FakeStream(fake_io)})

        # Rate-limiter bypassed here (always-emit) - this test's purpose is to prove
        # running totals accumulate correctly across chunks, not to test the 10 Hz
        # backpressure coalescing itself (see test_rapid_progress_ticks_are_coalesced
        # for that; 29-ipc-protocol.md section 9).
        with (
            patch(_PATCH_TARGET, return_value=session),
            patch.object(ProgressRateLimiter, "should_emit", return_value=True),
        ):
            evidence_list = [e async for e in engine.execute(context)]

        progress = [e for e in evidence_list if e.kind == "download.progress"]
        assert [p.fields["bytesDownloaded"] for p in progress] == [4, 10, 11]
        assert all(p.fields["totalBytes"] is None for p in progress)
        assert evidence_list[-1].kind == "download.completed"
        assert evidence_list[-1].fields["sizeBytes"] == 11

    @pytest.mark.asyncio()
    async def test_rapid_progress_ticks_are_coalesced(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        # 29-ipc-protocol.md section 9: "coalesce byte/rate/ETA progress to at most
        # 10 Hz". These chunks arrive with no real delay between them (a synthetic
        # FakeStreamIO), so at most one progress tick should survive the rate limiter -
        # far fewer than the 50 chunks fed in, but the terminal download.completed
        # event must still report the true final size regardless.
        context = _make_context(tmp_path)
        chunks = [b"x"] * 50
        fake_io = FakeStreamIO(chunks)
        session = _mock_session({"best": FakeStream(fake_io)})

        with patch(_PATCH_TARGET, return_value=session):
            evidence_list = [e async for e in engine.execute(context)]

        progress = [e for e in evidence_list if e.kind == "download.progress"]
        assert len(progress) < len(chunks)
        assert evidence_list[-1].kind == "download.completed"
        assert evidence_list[-1].fields["sizeBytes"] == 50

    @pytest.mark.asyncio()
    async def test_format_selector_picks_named_quality(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = _make_context(tmp_path, format_selector="720p")
        wanted_io = FakeStreamIO([b"picked"])
        other_io = FakeStreamIO([b"not-picked"])
        session = _mock_session({"best": FakeStream(other_io), "720p": FakeStream(wanted_io)})

        with patch(_PATCH_TARGET, return_value=session):
            evidence_list = [e async for e in engine.execute(context)]

        assert context.output_path.read_bytes() == b"picked"
        assert evidence_list[-1].fields["sizeBytes"] == 6

    @pytest.mark.asyncio()
    async def test_timeout_with_partial_data_yields_completed(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = _make_context(tmp_path, timeout_seconds=1)
        fake_io = FakeStreamIO([b"partial-data"], block_seconds=1.3)
        session = _mock_session({"best": FakeStream(fake_io)})

        with patch(_PATCH_TARGET, return_value=session):
            evidence_list = [e async for e in engine.execute(context)]

        assert context.output_path.read_bytes() == b"partial-data"
        assert evidence_list[-1].kind == "download.completed"
        assert evidence_list[-1].fields["sizeBytes"] == len(b"partial-data")
        assert fake_io.closed is True

    @pytest.mark.asyncio()
    async def test_timeout_with_zero_data_raises_dl001(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = _make_context(tmp_path, timeout_seconds=1)
        fake_io = FakeStreamIO([], block_seconds=1.3)
        session = _mock_session({"best": FakeStream(fake_io)})

        with (
            patch(_PATCH_TARGET, return_value=session),
            pytest.raises(DownloadEngineError) as excinfo,
        ):
            async for _ in engine.execute(context):
                pass

        assert excinfo.value.code == "DL-001"
        assert "timeout" in str(excinfo.value)
        assert context.output_path.exists()
        assert context.output_path.read_bytes() == b""
        assert fake_io.closed is True

    @pytest.mark.asyncio()
    async def test_no_plugin_error_raises_ext002(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        import streamlink as sl

        context = _make_context(tmp_path)
        session = MagicMock()
        session.streams.side_effect = sl.NoPluginError(  # pyright: ignore[reportPrivateImportUsage]
            "No plugin for URL"
        )

        with (
            patch(_PATCH_TARGET, return_value=session),
            pytest.raises(DownloadEngineError) as excinfo,
        ):
            async for _ in engine.execute(context):
                pass

        assert excinfo.value.code == "EXT-002"
        assert excinfo.value.is_retryable is True
        assert not context.output_path.exists()

    @pytest.mark.asyncio()
    async def test_plugin_error_raises_ext002(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        import streamlink as sl

        context = _make_context(tmp_path)
        session = MagicMock()
        session.streams.side_effect = sl.PluginError(  # pyright: ignore[reportPrivateImportUsage]
            "Connection failed"
        )

        with (
            patch(_PATCH_TARGET, return_value=session),
            pytest.raises(DownloadEngineError) as excinfo,
        ):
            async for _ in engine.execute(context):
                pass

        assert excinfo.value.code == "EXT-002"
        assert excinfo.value.is_retryable is True

    @pytest.mark.asyncio()
    async def test_no_streams_raises_dl001(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = _make_context(tmp_path)
        session = _mock_session({})

        with (
            patch(_PATCH_TARGET, return_value=session),
            pytest.raises(DownloadEngineError) as excinfo,
        ):
            async for _ in engine.execute(context):
                pass

        assert excinfo.value.code == "DL-001"
        assert excinfo.value.is_retryable is False

    @pytest.mark.asyncio()
    async def test_requested_quality_missing_raises_dl001(
        self, engine: StreamlinkDownloadEngine, tmp_path: Path
    ) -> None:
        context = _make_context(tmp_path, format_selector="1080p")
        session = _mock_session({"best": FakeStream(FakeStreamIO([b"x"]))})

        with (
            patch(_PATCH_TARGET, return_value=session),
            pytest.raises(DownloadEngineError) as excinfo,
        ):
            async for _ in engine.execute(context):
                pass

        assert excinfo.value.code == "DL-001"

    def test_error_message_never_contains_raw_url(self) -> None:
        # DownloadEngineError messages built from redacted exception text must never
        # embed the raw URL, matching the project-wide "never leak the raw URL" rule.
        from mediatrace_worker.downloaders.streamlink_downloader import (
            _safe_exception_text,  # pyright: ignore[reportPrivateUsage]
        )

        exc = RuntimeError(
            "failed for https://user:pass@secret.example.com/abc123456789012345678901?token=SEKRET"
        )
        text = _safe_exception_text(exc)
        assert "secret.example.com" not in text
        assert "SEKRET" not in text
        assert "user:pass" not in text
