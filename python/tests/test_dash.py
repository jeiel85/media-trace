from __future__ import annotations

import httpx
import pytest
import respx
from pydantic import HttpUrl

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.adapters.dash import DashAdapter
from mediatrace_worker.analyzers.contracts import AnalyzerContext
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

MANIFEST_URL = "https://media.example/manifest.mpd"

# One Period, two AdaptationSets: "a1" (unprotected, video, two Representations at
# different bandwidths/resolutions) and "a2" (protected via a ContentProtection child,
# single Representation) -- covers both the plain mapping contract and the protection
# escalation/isolation contract in one fixture.
MPD_WITH_PROTECTION = """<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT1H2M3S"
     profiles="urn:mpeg:dash:profile:isoff-on-demand:2011">
  <Period id="p1">
    <AdaptationSet id="a1" mimeType="video/mp4" lang="en">
      <Representation id="r1" bandwidth="1000000" width="1280" height="720"
                       codecs="avc1.640028" frameRate="30"/>
      <Representation id="r2" bandwidth="2000000" width="1920" height="1080" codecs="avc1.64002a"/>
    </AdaptationSet>
    <AdaptationSet id="a2" mimeType="video/mp4">
      <ContentProtection schemeIdUri="urn:mpeg:dash:mp4protection:2011" value="cenc"/>
      <Representation id="r3" bandwidth="500000" width="640" height="360" codecs="avc1.42001e"/>
    </AdaptationSet>
  </Period>
</MPD>"""

MPD_NO_DURATION = """<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="dynamic">
  <Period id="p1">
    <AdaptationSet id="a1" mimeType="video/mp4">
      <Representation id="r1" bandwidth="1000000" width="1280" height="720" codecs="avc1.640028"/>
    </AdaptationSet>
  </Period>
</MPD>"""

MALFORMED_MPD = """<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period id="p1">
    <AdaptationSet id="a1" mimeType="video/mp4">
</MPD>"""

XXE_MPD = """<?xml version="1.0"?>
<!DOCTYPE MPD [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period id="p1">
    <AdaptationSet id="a1" mimeType="video/mp4">
      <Representation id="r1" bandwidth="1000000" codecs="&xxe;"/>
    </AdaptationSet>
  </Period>
</MPD>"""


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@pytest.fixture(autouse=True)
def _approved_dns(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)


def _policy(*hosts: str) -> NetworkTargetPolicy:
    return NetworkTargetPolicy(approved_hosts=frozenset(hosts))


def _make_context(url: str = MANIFEST_URL) -> AnalyzerContext:
    return AnalyzerContext(operationId="op-test", pageUrl=HttpUrl(url))


class TestDashAdapter:
    def _adapter(self, client: httpx.AsyncClient) -> DashAdapter:
        return DashAdapter(client=client, policy=_policy("media.example"), limits=WorkerLimits())

    def test_adapter_id(self) -> None:
        assert DashAdapter.adapter_id == "dash"

    @pytest.mark.asyncio
    async def test_representations_mapped_with_bandwidth_width_height_codec(self) -> None:
        with respx.mock(assert_all_called=True) as router:
            router.get(MANIFEST_URL).mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/dash+xml"},
                    content=MPD_WITH_PROTECTION.encode("utf-8"),
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = self._adapter(client)
                evidence_list = [e async for e in adapter.analyze(_make_context())]

        candidates = [e for e in evidence_list if e.kind == "candidate"]
        assert len(candidates) == 3
        by_format_id = {e.fields["formatId"]: e.fields for e in candidates}

        r1 = by_format_id["r1"]
        assert r1["bandwidth"] == 1000000
        assert r1["width"] == 1280
        assert r1["height"] == 720
        assert r1["codec"] == "avc1.640028"
        assert r1["language"] == "en"
        assert r1["mediaType"] == "video/mp4"
        assert r1["engine"] == "dash"
        assert r1["metadata"]["frameRate"] == "30"
        assert r1["metadata"]["periodId"] == "p1"
        assert r1["metadata"]["adaptationSetId"] == "a1"
        assert r1["metadata"]["mediaPresentationDurationSeconds"] == pytest.approx(3723.0)

        r2 = by_format_id["r2"]
        assert r2["bandwidth"] == 2000000
        assert r2["width"] == 1920
        assert r2["height"] == 1080
        assert r2["codec"] == "avc1.64002a"

    @pytest.mark.asyncio
    async def test_content_protection_marks_only_its_own_adaptation_set(self) -> None:
        with respx.mock(assert_all_called=True) as router:
            router.get(MANIFEST_URL).mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/dash+xml"},
                    content=MPD_WITH_PROTECTION.encode("utf-8"),
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = self._adapter(client)
                evidence_list = [e async for e in adapter.analyze(_make_context())]

        candidates = [e for e in evidence_list if e.kind == "candidate"]
        by_format_id = {e.fields["formatId"]: e.fields for e in candidates}
        assert by_format_id["r1"]["protected"] is False
        assert by_format_id["r2"]["protected"] is False
        assert by_format_id["r3"]["protected"] is True

        protection_signals = [e for e in evidence_list if e.kind == "protection.signal"]
        assert len(protection_signals) == 1
        assert protection_signals[0].engine == "dash"
        assert protection_signals[0].fields["schemeIdUri"] == "urn:mpeg:dash:mp4protection:2011"
        assert protection_signals[0].fields["value"] == "cenc"

    @pytest.mark.asyncio
    async def test_malformed_xml_yields_single_failure_and_does_not_crash(self) -> None:
        with respx.mock(assert_all_called=True) as router:
            router.get(MANIFEST_URL).mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/dash+xml"},
                    content=MALFORMED_MPD.encode("utf-8"),
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = self._adapter(client)
                evidence_list = [e async for e in adapter.analyze(_make_context())]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "engine.failure"
        assert evidence_list[0].fields["engine"] == "dash"

    @pytest.mark.asyncio
    async def test_xxe_entity_injection_fails_safely_without_resolving_entity(self) -> None:
        with respx.mock(assert_all_called=True) as router:
            router.get(MANIFEST_URL).mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/dash+xml"},
                    content=XXE_MPD.encode("utf-8"),
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = self._adapter(client)
                evidence_list = [e async for e in adapter.analyze(_make_context())]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "engine.failure"
        # No candidate/evidence may contain anything resembling resolved file content
        # (e.g. a typical /etc/passwd "root:" line): the SYSTEM identifier string itself
        # is fine (it was never fetched/resolved), only resolved *content* would be a leak.
        serialized = repr(evidence_list)
        assert "root:" not in serialized
        assert "/bin/" not in serialized
        assert not any(e.kind == "candidate" for e in evidence_list)

    @pytest.mark.asyncio
    async def test_missing_media_presentation_duration_does_not_crash(self) -> None:
        with respx.mock(assert_all_called=True) as router:
            router.get(MANIFEST_URL).mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/dash+xml"},
                    content=MPD_NO_DURATION.encode("utf-8"),
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = self._adapter(client)
                evidence_list = [e async for e in adapter.analyze(_make_context())]

        candidates = [e for e in evidence_list if e.kind == "candidate"]
        assert len(candidates) == 1
        assert "mediaPresentationDurationSeconds" not in candidates[0].fields["metadata"]

    @pytest.mark.asyncio
    async def test_candidate_to_evidence_and_model(self) -> None:
        async with httpx.AsyncClient() as client:
            adapter = DashAdapter(
                client=client,
                policy=_policy("media.example"),
                limits=WorkerLimits(),
            )
            candidate = MediaCandidate(
                sourceUrl=HttpUrl(MANIFEST_URL),
                manifestUrl=HttpUrl(MANIFEST_URL),
                mediaType="video/mp4",
                engine="dash",
                formatId="r1",
            )
            evidence = adapter.candidate_to_evidence(candidate)
        assert evidence.engine == "dash"
        assert evidence.kind == "candidate"
