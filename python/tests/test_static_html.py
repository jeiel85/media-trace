from __future__ import annotations

import httpx
import pytest
import respx
from pydantic import HttpUrl

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.analyzers.contracts import AnalyzerContext
from mediatrace_worker.analyzers.static_html import StaticHtmlAnalyzer
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.security.network_policy import NetworkTargetPolicy


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _policy(*hosts: str) -> NetworkTargetPolicy:
    return NetworkTargetPolicy(approved_hosts=frozenset(hosts))


def _make_context(url: str) -> AnalyzerContext:
    return AnalyzerContext(operationId="op-test", pageUrl=HttpUrl(url))


class TestStaticHtmlAnalyzer:
    def test_adapter_id(self) -> None:
        assert StaticHtmlAnalyzer.adapter_id == "static-html"

    @pytest.mark.asyncio()
    async def test_video_source_tag_produces_candidate(self) -> None:
        html = b"""
        <html><body>
        <video><source src="/media/video.mp4" type="video/mp4"></video>
        </body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        evidence = evidence_list[0]
        assert evidence.kind == "candidate"
        assert evidence.fields["engine"] == "static-html"
        assert evidence.fields["sourceUrl"] == "https://media.example/media/video.mp4"
        assert evidence.fields["mediaType"] == "video/mp4"

    @pytest.mark.asyncio()
    async def test_video_direct_src_and_multiple_sources_all_produce_candidates(self) -> None:
        html = b"""
        <html><body>
        <video src="/direct.mp4">
            <source src="/a.webm" type="video/webm">
            <source src="/b.mp4" type="video/mp4">
        </video>
        <audio><source src="/c.mp3" type="audio/mpeg"></audio>
        </body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        source_urls = {e.fields["sourceUrl"] for e in evidence_list}
        assert source_urls == {
            "https://media.example/direct.mp4",
            "https://media.example/a.webm",
            "https://media.example/b.mp4",
            "https://media.example/c.mp3",
        }

    @pytest.mark.asyncio()
    async def test_json_ld_video_object_produces_candidate_from_content_url(self) -> None:
        html = b"""
        <html><head>
        <script type="application/ld+json">
        {"@type": "VideoObject", "contentUrl": "https://cdn.example.com/video.mp4",
         "name": "Test Video", "description": "A test", "duration": "PT1M30S"}
        </script>
        </head><body></body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        fields = evidence_list[0].fields
        assert fields["sourceUrl"] == "https://cdn.example.com/video.mp4"
        assert fields["mediaType"] == "video"
        assert fields["metadata"]["name"] == "Test Video"
        assert fields["metadata"]["description"] == "A test"
        assert fields["metadata"]["duration"] == "PT1M30S"

    @pytest.mark.asyncio()
    async def test_json_ld_type_list_and_embed_url_fallback(self) -> None:
        html = b"""
        <html><head>
        <script type="application/ld+json">
        {"@type": ["Thing", "AudioObject"], "embedUrl": "/embed/audio.mp3"}
        </script>
        </head><body></body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        fields = evidence_list[0].fields
        assert fields["sourceUrl"] == "https://media.example/embed/audio.mp3"
        assert fields["mediaType"] == "audio"

    @pytest.mark.asyncio()
    async def test_malformed_json_ld_does_not_crash_and_other_evidence_still_yielded(
        self,
    ) -> None:
        html = b"""
        <html><body>
        <video src="/v.mp4"></video>
        <script type="application/ld+json">{not valid json at all</script>
        </body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "candidate"
        assert evidence_list[0].fields["sourceUrl"] == "https://media.example/v.mp4"
        assert all(e.kind != "engine.failure" for e in evidence_list)

    @pytest.mark.asyncio()
    async def test_og_video_meta_produces_candidate(self) -> None:
        html = b"""
        <html><head>
        <meta property="og:video" content="https://cdn.example.com/og.mp4">
        </head><body></body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        fields = evidence_list[0].fields
        assert fields["sourceUrl"] == "https://cdn.example.com/og.mp4"
        assert fields["metadata"]["ogProperty"] == "og:video"

    @pytest.mark.asyncio()
    async def test_og_video_properties_dedupe_same_resolved_url(self) -> None:
        html = b"""
        <html><head>
        <meta property="og:video" content="https://cdn.example.com/og.mp4">
        <meta property="og:video:url" content="https://cdn.example.com/og.mp4">
        <meta property="og:video:secure_url" content="https://cdn.example.com/other.mp4">
        </head><body></body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        source_urls = [e.fields["sourceUrl"] for e in evidence_list]
        assert source_urls == [
            "https://cdn.example.com/og.mp4",
            "https://cdn.example.com/other.mp4",
        ]

    @pytest.mark.asyncio()
    async def test_page_with_no_media_yields_no_candidates(self) -> None:
        html = b"<html><body><p>No media here.</p></body></html>"
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert evidence_list == []

    @pytest.mark.asyncio()
    async def test_disallowed_content_type_yields_single_failure_evidence(self) -> None:
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/binary").mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/octet-stream"},
                    content=b"binary",
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), WorkerLimits())
                context = _make_context("https://media.example/binary")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "engine.failure"
        assert evidence_list[0].fields["errorType"] == "FetchRejected"
        assert evidence_list[0].fields["engine"] == "static-html"

    @pytest.mark.asyncio()
    async def test_oversized_body_yields_single_failure_evidence(self) -> None:
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/big").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=b"<html>" + b"x" * 4096
                )
            )
            limits = WorkerLimits(maxHtmlBytes=1024)
            async with create_http_client(timeout_seconds=5) as client:
                adapter = StaticHtmlAnalyzer(client, _policy("media.example"), limits)
                context = _make_context("https://media.example/big")
                evidence_list = [e async for e in adapter.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "engine.failure"
        assert evidence_list[0].fields["errorType"] == "FetchRejected"
