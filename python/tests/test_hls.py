from __future__ import annotations

import json

import httpx
import pytest
import respx
from pydantic import HttpUrl

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.adapters.hls import HlsAdapter
from mediatrace_worker.analyzers.contracts import AnalyzerContext
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

MASTER_M3U8 = """#EXTM3U
#EXT-X-VERSION:6
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,CODECS="avc1.4d401e,mp4a.40.2"
low/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,CODECS="avc1.4d401f,mp4a.40.2"
mid/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2"
high/index.m3u8
"""

MEDIA_VOD_M3U8 = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:6
#EXT-X-PLAYLIST-TYPE:VOD
#EXTINF:6.0,
segment0.ts
#EXTINF:6.0,
segment1.ts
#EXT-X-ENDLIST
"""

MEDIA_LIVE_M3U8 = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:6
#EXT-X-MEDIA-SEQUENCE:10
#EXTINF:6.0,
segment10.ts
"""

PROTECTED_KEY_URI = "https://keys.example/k?token=SECRET123"
PROTECTED_M3U8 = f"""#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:6
#EXT-X-PLAYLIST-TYPE:VOD
#EXT-X-KEY:METHOD=AES-128,URI="{PROTECTED_KEY_URI}",IV=0x0123456789ABCDEF0123456789ABCDEF,KEYFORMAT="identity"
#EXTINF:6.0,
segment0.ts
#EXTINF:6.0,
segment1.ts
#EXT-X-ENDLIST
"""

RELATIVE_MASTER_M3U8 = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360
variants/low.m3u8
"""

MEDIA_GROUP_M3U8 = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aac",NAME="English",LANGUAGE="en",DEFAULT=YES,AUTOSELECT=YES,URI="audio/en/index.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,AUDIO="aac"
video/low.m3u8
"""

PYDANTIC_URL = "https://media.example/master.m3u8"


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _make_context(url: str = PYDANTIC_URL) -> AnalyzerContext:
    return AnalyzerContext(operationId="op-test", pageUrl=HttpUrl(url))


def _make_adapter(client: httpx.AsyncClient, *hosts: str) -> HlsAdapter:
    policy = NetworkTargetPolicy(approved_hosts=frozenset(hosts))
    return HlsAdapter(client=client, policy=policy, limits=WorkerLimits())


def test_adapter_id_and_capabilities() -> None:
    adapter = HlsAdapter(
        client=httpx.AsyncClient(),
        policy=NetworkTargetPolicy(),
        limits=WorkerLimits(),
    )
    assert adapter.adapter_id == "hls"
    assert adapter.id == "hls"
    caps = adapter.get_capabilities()
    assert "hls" in caps
    assert "protection-signal" in caps


@pytest.mark.asyncio()
async def test_master_playlist_yields_variant_candidates() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/master.m3u8").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/vnd.apple.mpegurl"},
                content=MASTER_M3U8.encode("utf-8"),
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "media.example")
            context = _make_context("https://media.example/master.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 3
    assert all(e.kind == "candidate" for e in evidence_list)
    assert all(e.fields["engine"] == "hls" for e in evidence_list)
    assert all(e.fields["mediaType"] == "hls" for e in evidence_list)
    assert all(
        e.fields["manifestUrl"] == "https://media.example/master.m3u8" for e in evidence_list
    )

    bandwidths = sorted(e.fields["bandwidth"] for e in evidence_list)
    assert bandwidths == [800000, 2500000, 5000000]

    high = next(e for e in evidence_list if e.fields["bandwidth"] == 5000000)
    assert high.fields["width"] == 1920
    assert high.fields["height"] == 1080
    assert high.fields["codec"] == "avc1.640028,mp4a.40.2"
    assert high.fields["quality"] == "1920x1080"
    assert high.fields["sourceUrl"] == "https://media.example/high/index.m3u8"
    assert high.fields["protected"] is False


@pytest.mark.asyncio()
async def test_media_vod_playlist_yields_single_candidate_with_vod_flag() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/vod/index.m3u8").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/x-mpegurl"},
                content=MEDIA_VOD_M3U8.encode("utf-8"),
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "media.example")
            context = _make_context("https://media.example/vod/index.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 1
    evidence = evidence_list[0]
    assert evidence.kind == "candidate"
    assert evidence.fields["sourceUrl"] == "https://media.example/vod/index.m3u8"
    assert evidence.fields["mediaType"] == "hls"
    assert evidence.fields["metadata"]["live"] is False
    assert evidence.fields["metadata"]["segmentCount"] == 2
    assert evidence.fields["protected"] is False


@pytest.mark.asyncio()
async def test_media_live_playlist_marks_live_true() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/live/index.m3u8").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/vnd.apple.mpegurl"},
                content=MEDIA_LIVE_M3U8.encode("utf-8"),
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "media.example")
            context = _make_context("https://media.example/live/index.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 1
    assert evidence_list[0].fields["metadata"]["live"] is True
    assert evidence_list[0].fields["metadata"]["segmentCount"] == 1


@pytest.mark.asyncio()
async def test_protected_key_marks_candidate_and_never_leaks_key_uri() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/protected/index.m3u8").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/vnd.apple.mpegurl"},
                content=PROTECTED_M3U8.encode("utf-8"),
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "media.example")
            context = _make_context("https://media.example/protected/index.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 2
    candidate = next(e for e in evidence_list if e.kind == "candidate")
    assert candidate.fields["protected"] is True

    signal = next(e for e in evidence_list if e.kind == "protection.signal")
    assert signal.fields["method"] == "AES-128"
    assert signal.fields["keyformat"] == "identity"
    assert "uri" not in signal.fields

    # Security-critical assertion: the literal key URI must never appear anywhere
    # in any yielded evidence (fields or safeUrl), across the entire evidence set.
    serialized = json.dumps([e.model_dump(mode="json") for e in evidence_list])
    assert PROTECTED_KEY_URI not in serialized
    assert "keys.example" not in serialized
    assert "SECRET123" not in serialized


@pytest.mark.asyncio()
async def test_relative_variant_uri_resolved_to_absolute() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/hls/master.m3u8").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/vnd.apple.mpegurl"},
                content=RELATIVE_MASTER_M3U8.encode("utf-8"),
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "media.example")
            context = _make_context("https://media.example/hls/master.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 1
    assert evidence_list[0].fields["sourceUrl"] == "https://media.example/hls/variants/low.m3u8"


@pytest.mark.asyncio()
async def test_media_group_entries_yield_candidates_with_language_and_group_metadata() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/groups/master.m3u8").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/vnd.apple.mpegurl"},
                content=MEDIA_GROUP_M3U8.encode("utf-8"),
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "media.example")
            context = _make_context("https://media.example/groups/master.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 2
    audio = next(e for e in evidence_list if e.fields["sourceUrl"].endswith("audio/en/index.m3u8"))
    assert audio.fields["language"] == "en"
    assert audio.fields["metadata"]["groupId"] == "aac"
    assert audio.fields["metadata"]["type"] == "AUDIO"


@pytest.mark.asyncio()
async def test_fetch_rejected_yields_single_failure_evidence() -> None:
    with respx.mock(assert_all_called=True) as router:
        router.get("https://media.example/bad.m3u8").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/octet-stream"},
                content=b"binary",
            )
        )
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "media.example")
            context = _make_context("https://media.example/bad.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 1
    assert evidence_list[0].kind == "engine.failure"
    assert evidence_list[0].fields["errorType"] == "FetchRejected"


@pytest.mark.asyncio()
async def test_unapproved_host_yields_single_failure_evidence() -> None:
    with respx.mock(assert_all_called=False):
        async with create_http_client(timeout_seconds=5) as client:
            adapter = _make_adapter(client, "other.example")
            context = _make_context("https://media.example/master.m3u8")
            evidence_list = [e async for e in adapter.analyze(context)]

    assert len(evidence_list) == 1
    assert evidence_list[0].kind == "engine.failure"
    assert evidence_list[0].fields["errorType"] == "NetworkTargetRejected"
