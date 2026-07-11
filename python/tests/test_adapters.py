from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from pydantic import HttpUrl, ValidationError
from streamlink.stream.hls.hls import HLSStream
from streamlink.stream.http import HTTPStream

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.adapters.base import AdapterError, MediaCandidate
from mediatrace_worker.adapters.chain import build_extractor_chain
from mediatrace_worker.adapters.registry import AdapterRegistry, create_default_registry
from mediatrace_worker.adapters.streamlink import StreamlinkAdapter
from mediatrace_worker.adapters.ytdlp import YtDlpAdapter
from mediatrace_worker.analyzers.contracts import AnalyzerContext
from mediatrace_worker.analyzers.pipeline import AnalyzerPipeline
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

PYDANTIC_URL = "https://example.com/video"


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _policy(*hosts: str) -> NetworkTargetPolicy:
    return NetworkTargetPolicy(approved_hosts=frozenset(hosts))


def _make_context(url: str = PYDANTIC_URL) -> AnalyzerContext:
    return AnalyzerContext(operationId="op-test", pageUrl=HttpUrl(url))


def _yt_dlp_raw() -> dict[str, Any]:
    return {
        "id": "vid123",
        "title": "Test Video",
        "webpage_url": PYDANTIC_URL,
        "original_url": PYDANTIC_URL,
        "extractor_key": "generic",
        "duration": 120.5,
        "uploader": "TestChannel",
        "formats": [
            {
                "url": "https://cdn.example.com/720p.mp4",
                "format_id": "137",
                "format": "137 - 1080p",
                "format_note": "1080p",
                "width": 1920,
                "height": 1080,
                "vcodec": "avc1.640028",
                "acodec": "none",
                "tbr": 5000,
                "ext": "mp4",
                "fps": 30,
                "filesize": 75000000,
            },
            {
                "url": "https://cdn.example.com/360p.mp4",
                "format_id": "18",
                "format": "18 - 360p",
                "format_note": "360p",
                "width": 640,
                "height": 360,
                "vcodec": "avc1.42001E",
                "acodec": "mp4a.40.2",
                "tbr": 800,
                "ext": "mp4",
                "fps": 30,
            },
        ],
    }


class TestMediaCandidate:
    def test_frozen_model(self) -> None:
        candidate = MediaCandidate(
            sourceUrl=HttpUrl("https://example.com/test.mp4"),
            mediaType="hls",
            engine="yt-dlp",
        )
        with pytest.raises(ValidationError):
            candidate.engine = "other"

    def test_model_dump_json(self) -> None:
        candidate = MediaCandidate(
            sourceUrl=HttpUrl("https://example.com/test.mp4"),
            mediaType="hls",
            engine="streamlink",
            quality="best",
        )
        data = candidate.model_dump(mode="json")
        assert data["sourceUrl"] == "https://example.com/test.mp4"
        assert data["mediaType"] == "hls"
        assert data["quality"] == "best"


class TestAdapterError:
    def test_frozen_model(self) -> None:
        error = AdapterError(engine="test", errorType="TestError", message="oops")
        with pytest.raises(ValidationError):
            error.engine = "other"


class TestYtDlpAdapter:
    @pytest.fixture()
    def adapter(self) -> YtDlpAdapter:
        return YtDlpAdapter(_policy("example.com"))

    def test_adapter_id(self, adapter: YtDlpAdapter) -> None:
        assert adapter.adapter_id == "yt-dlp"

    def test_capabilities(self, adapter: YtDlpAdapter) -> None:
        caps = adapter.get_capabilities()
        assert "hls" in caps
        assert "dash" in caps
        assert "metadata" in caps

    @pytest.mark.asyncio()
    async def test_normalize_single_format(self, adapter: YtDlpAdapter) -> None:
        raw: dict[str, Any] = {
            "id": "vid1",
            "title": "S",
            "webpage_url": PYDANTIC_URL,
            "extractor_key": "generic",
            "formats": [],
            "url": "https://cdn.example.com/video.mp4",
            "format": "mp4",
            "format_note": "720p",
            "width": 1280,
            "height": 720,
            "vcodec": "avc1",
            "tbr": 3000,
            "language": "en",
            "format_id": "0",
        }
        context = _make_context()
        candidates = adapter._normalize_info(raw, context)  # pyright: ignore[reportPrivateUsage]
        assert len(candidates) == 1
        c = candidates[0]
        assert c.engine == "yt-dlp"
        assert c.width == 1280
        assert c.height == 720
        assert c.extractorKey == "generic"

    @pytest.mark.asyncio()
    async def test_normalize_formats(self, adapter: YtDlpAdapter) -> None:
        raw = _yt_dlp_raw()
        context = _make_context()
        candidates = adapter._normalize_info(raw, context)  # pyright: ignore[reportPrivateUsage]
        assert len(candidates) == 2
        assert candidates[0].formatId == "137"
        assert candidates[1].formatId == "18"

    @pytest.mark.asyncio()
    async def test_no_info_yields_failure(self, adapter: YtDlpAdapter) -> None:
        context = _make_context()
        mock_ydl = MagicMock()
        mock_ydl.extract_info.return_value = None
        mock_ydl.sanitize_info.return_value = {}
        mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
        mock_ydl.__exit__ = MagicMock(return_value=False)
        with patch("mediatrace_worker.adapters.ytdlp.yt_dlp.YoutubeDL", return_value=mock_ydl):
            evidence_list = [e async for e in adapter.analyze(context)]
            assert len(evidence_list) == 1
            assert evidence_list[0].kind == "engine.failure"

    @pytest.mark.asyncio()
    async def test_extract_info_calls_thread(self, adapter: YtDlpAdapter) -> None:
        context = _make_context()
        raw = _yt_dlp_raw()
        mock_ydl = MagicMock()
        mock_ydl.extract_info.return_value = raw
        mock_ydl.sanitize_info.return_value = raw
        mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
        mock_ydl.__exit__ = MagicMock(return_value=False)
        with (
            patch("mediatrace_worker.adapters.ytdlp.yt_dlp.YoutubeDL", return_value=mock_ydl),
            patch(
                "mediatrace_worker.adapters.ytdlp.asyncio.to_thread",
                wraps=__import__("asyncio").to_thread,
            ),
        ):
            evidence_list = [e async for e in adapter.analyze(context)]
            assert len(evidence_list) == 2
            assert all(e.kind == "candidate" for e in evidence_list)

    @pytest.mark.asyncio()
    async def test_download_error_yields_failure(self, adapter: YtDlpAdapter) -> None:
        import yt_dlp.utils

        context = _make_context()
        mock_ydl = MagicMock()
        mock_ydl.extract_info.side_effect = yt_dlp.utils.DownloadError("Unsupported URL")
        mock_ydl.__enter__ = MagicMock(return_value=mock_ydl)
        mock_ydl.__exit__ = MagicMock(return_value=False)
        with patch("mediatrace_worker.adapters.ytdlp.yt_dlp.YoutubeDL", return_value=mock_ydl):
            evidence_list = [e async for e in adapter.analyze(context)]
            assert len(evidence_list) == 1
            assert evidence_list[0].kind == "engine.failure"
            assert evidence_list[0].fields["errorType"] == "UnsupportedExtractor"

    def test_normalize_error(self, adapter: YtDlpAdapter) -> None:
        exc = ValueError("something broke")
        error = adapter.normalize_error(exc)
        assert error.engine == "yt-dlp"
        assert error.errorType == "ValueError"
        assert error.recoverable is True

    def test_candidate_to_evidence(self, adapter: YtDlpAdapter) -> None:
        candidate = MediaCandidate(
            sourceUrl=HttpUrl("https://example.com/v.mp4"),
            mediaType="http",
            engine="yt-dlp",
        )
        evidence = adapter.candidate_to_evidence(candidate)
        assert evidence.engine == "yt-dlp"
        assert evidence.kind == "candidate"
        assert evidence.fields["sourceUrl"] == "https://example.com/v.mp4"

    @pytest.mark.asyncio()
    async def test_dns_failure_during_validation_yields_failure_not_raise(
        self, adapter: YtDlpAdapter, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A DNS resolution failure inside NetworkTargetPolicy.validate_url raises
        # socket.gaierror, not NetworkTargetRejected - this must still be caught and
        # turned into engine.failure evidence, not propagate out of analyze() and
        # break the orchestrator's per-adapter exception isolation.
        import socket

        def _raise_gaierror(_host: str, _port: int) -> tuple[str, ...]:
            raise socket.gaierror("simulated DNS failure")

        monkeypatch.setattr(network_policy_module, "_resolve_addresses", _raise_gaierror)
        context = _make_context()

        evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "engine.failure"
        assert evidence_list[0].fields["errorType"] == "gaierror"


class TestStreamlinkAdapter:
    @pytest.fixture()
    def adapter(self) -> StreamlinkAdapter:
        return StreamlinkAdapter(_policy("example.com"))

    def test_adapter_id(self, adapter: StreamlinkAdapter) -> None:
        assert adapter.adapter_id == "streamlink"

    def test_capabilities(self, adapter: StreamlinkAdapter) -> None:
        caps = adapter.get_capabilities()
        assert "hls" in caps
        assert "streams" in caps

    @pytest.mark.asyncio()
    async def test_no_plugin_yields_failure(self, adapter: StreamlinkAdapter) -> None:
        import streamlink as sl

        context = _make_context()
        mock_session = MagicMock()
        mock_session.streams.side_effect = sl.NoPluginError(  # pyright: ignore[reportPrivateImportUsage]
            "No plugin for URL"
        )
        with patch(
            "mediatrace_worker.adapters.streamlink.streamlink.Streamlink", return_value=mock_session
        ):
            evidence_list = [e async for e in adapter.analyze(context)]
            assert len(evidence_list) == 1
            assert evidence_list[0].kind == "engine.failure"
            assert evidence_list[0].fields["errorType"] == "NoPlugin"

    @pytest.mark.asyncio()
    async def test_plugin_error_yields_failure(self, adapter: StreamlinkAdapter) -> None:
        import streamlink as sl

        context = _make_context()
        mock_session = MagicMock()
        mock_session.streams.side_effect = sl.PluginError(  # pyright: ignore[reportPrivateImportUsage]
            "Connection failed"
        )
        with patch(
            "mediatrace_worker.adapters.streamlink.streamlink.Streamlink", return_value=mock_session
        ):
            evidence_list = [e async for e in adapter.analyze(context)]
            assert len(evidence_list) == 1
            assert evidence_list[0].fields["errorType"] == "PluginError"

    @pytest.mark.asyncio()
    async def test_empty_streams_yields_failure(self, adapter: StreamlinkAdapter) -> None:
        context = _make_context()
        mock_session = MagicMock()
        mock_session.streams.return_value = {}
        with patch(
            "mediatrace_worker.adapters.streamlink.streamlink.Streamlink", return_value=mock_session
        ):
            evidence_list = [e async for e in adapter.analyze(context)]
            assert len(evidence_list) == 1
            assert evidence_list[0].fields["errorType"] == "NoStreams"

    @pytest.mark.asyncio()
    async def test_streams_normalized(self, adapter: StreamlinkAdapter) -> None:
        context = _make_context()
        mock_hls = MagicMock(spec=HLSStream)
        mock_hls.url = "https://live.example.com/stream.m3u8"
        mock_hls.plugin = "twitch"
        mock_http = MagicMock(spec=HTTPStream)
        mock_http.url = "https://live.example.com/direct.mp4"
        mock_http.plugin = "twitch"
        mock_session = MagicMock()
        mock_session.streams.return_value = {
            "best": mock_hls,
            "worst": mock_http,
        }
        with patch(
            "mediatrace_worker.adapters.streamlink.streamlink.Streamlink",
            return_value=mock_session,
        ):
            evidence_list = [e async for e in adapter.analyze(context)]
            assert len(evidence_list) == 2
            assert all(e.kind == "candidate" for e in evidence_list)
            media_types = {e.fields["quality"]: e.fields["mediaType"] for e in evidence_list}
            assert media_types == {"best": "hls", "worst": "http"}

    def test_candidate_to_evidence(self, adapter: StreamlinkAdapter) -> None:
        candidate = MediaCandidate(
            sourceUrl=HttpUrl("https://example.com/live.m3u8"),
            mediaType="hls",
            engine="streamlink",
            quality="best",
        )
        evidence = adapter.candidate_to_evidence(candidate)
        assert evidence.engine == "streamlink"
        assert evidence.kind == "candidate"

    def test_normalize_error(self, adapter: StreamlinkAdapter) -> None:
        exc = RuntimeError("internal error")
        error = adapter.normalize_error(exc)
        assert error.engine == "streamlink"
        assert error.errorType == "RuntimeError"

    @pytest.mark.asyncio()
    async def test_dns_failure_during_validation_yields_failure_not_raise(
        self, adapter: StreamlinkAdapter, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A DNS resolution failure inside NetworkTargetPolicy.validate_url raises
        # socket.gaierror, not NetworkTargetRejected - this must still be caught and
        # turned into engine.failure evidence, not propagate out of analyze() and
        # break the orchestrator's per-adapter exception isolation.
        import socket

        def _raise_gaierror(_host: str, _port: int) -> tuple[str, ...]:
            raise socket.gaierror("simulated DNS failure")

        monkeypatch.setattr(network_policy_module, "_resolve_addresses", _raise_gaierror)
        context = _make_context()

        evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "engine.failure"
        assert evidence_list[0].fields["errorType"] == "gaierror"


class TestRegistry:
    def test_create_default_registry(self) -> None:
        registry = create_default_registry(_policy("example.com"))
        assert len(registry.adapters) == 2
        ids = {a.adapter_id for a in registry.adapters}
        assert ids == {"yt-dlp", "streamlink"}

    def test_duplicate_adapter_id_raises(self) -> None:
        adapter_a = YtDlpAdapter(_policy("example.com"))
        adapter_b = YtDlpAdapter(_policy("example.com"))
        with pytest.raises(ValueError, match="duplicate"):
            AdapterRegistry.create([adapter_a, adapter_b])

    def test_get_adapter(self) -> None:
        registry = create_default_registry(_policy("example.com"))
        assert registry.get("yt-dlp") is not None
        assert registry.get("streamlink") is not None
        assert registry.get("nonexistent") is None

    def test_for_url(self) -> None:
        registry = create_default_registry(_policy("example.com"))
        yt = registry.adapters[0]
        if yt.adapter_id == "yt-dlp":
            assert registry.for_url("https://youtube.com/watch?v=123") == []


class TestExtractorChain:
    def test_build_extractor_chain_orders_ytdlp_before_streamlink(self) -> None:
        registry = create_default_registry(_policy("example.com"))
        chain = build_extractor_chain(registry)
        assert [a.adapter_id for a in chain] == ["yt-dlp", "streamlink"]

    @pytest.mark.asyncio()
    async def test_pipeline_runs_full_chain_with_provenance_and_fallback(self) -> None:
        registry = create_default_registry(_policy("example.com"))
        chain = build_extractor_chain(registry)
        pipeline = AnalyzerPipeline(analyzers=chain)
        context = _make_context()

        ytdlp = next(a for a in chain if a.adapter_id == "yt-dlp")
        mock_session = MagicMock()
        mock_session.streams.return_value = {}

        with (
            patch.object(ytdlp, "_build_options", side_effect=RuntimeError("boom")),
            patch(
                "mediatrace_worker.adapters.streamlink.streamlink.Streamlink",
                return_value=mock_session,
            ),
        ):
            evidence_list = [e async for e in pipeline.run(context)]

        # yt-dlp fails before entering its own try/except (options build itself raises),
        # so AnalyzerPipeline must catch it and still run streamlink afterward: this is
        # the engine-fallback chain MT-043 requires, with provenance preserved per engine.
        assert [e.engine for e in evidence_list] == ["yt-dlp", "streamlink"]
        assert all(e.kind == "engine.failure" for e in evidence_list)
        assert evidence_list[0].fields["errorType"] == "RuntimeError"
        assert evidence_list[1].fields["errorType"] == "NoStreams"
