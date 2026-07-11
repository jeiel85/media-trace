from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import httpx
import pytest
import respx
from pydantic import HttpUrl

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.analyzers.contracts import AnalyzerContext
from mediatrace_worker.analyzers.declarative_rule_analyzer import DeclarativeRuleAnalyzer
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.rules.loader import SiteRuleLoader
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


def _write_rule(tmp_path: Path, filename: str, payload: dict[str, object]) -> None:
    (tmp_path / filename).write_text(json.dumps(payload), encoding="utf-8")


def _rule_payload(
    *,
    rule_id: str,
    host_patterns: list[str],
    css_extraction_rules: list[Mapping[str, object]] | None = None,
    jmes_extraction_rules: list[Mapping[str, object]] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "schemaVersion": 1,
        "id": rule_id,
        "version": "1.0.0",
        "priority": 0,
        "hostPatterns": host_patterns,
        "enabled": True,
    }
    if css_extraction_rules is not None:
        payload["cssExtractionRules"] = css_extraction_rules
    if jmes_extraction_rules is not None:
        payload["jmesPathExtractionRules"] = jmes_extraction_rules
    return payload


_CSS_RULE = {"selector": "video source", "attribute": "src", "targetField": "SourceUrl"}


class TestDeclarativeRuleAnalyzer:
    @pytest.mark.asyncio()
    async def test_id_property(self, tmp_path: Path) -> None:
        async with create_http_client(timeout_seconds=5) as client:
            loader = SiteRuleLoader(root=tmp_path)
            analyzer = DeclarativeRuleAnalyzer(
                client, _policy("media.example"), WorkerLimits(), loader
            )
            assert analyzer.id == "site-rule"

    @pytest.mark.asyncio()
    async def test_css_extraction_rule_produces_one_candidate(self, tmp_path: Path) -> None:
        _write_rule(
            tmp_path,
            "rule.json",
            _rule_payload(
                rule_id="css-rule",
                host_patterns=["media.example"],
                css_extraction_rules=[_CSS_RULE],
            ),
        )
        html = b"""
        <html><body>
        <video><source src="https://cdn.example.com/video.mp4" type="video/mp4"></video>
        </body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                loader = SiteRuleLoader(root=tmp_path)
                analyzer = DeclarativeRuleAnalyzer(
                    client, _policy("media.example"), WorkerLimits(), loader
                )
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in analyzer.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "candidate"
        assert evidence_list[0].fields["sourceUrl"] == "https://cdn.example.com/video.mp4"
        assert evidence_list[0].fields["engine"] == "site-rule"

    @pytest.mark.asyncio()
    async def test_jmespath_extraction_rule_produces_expected_candidate(
        self, tmp_path: Path
    ) -> None:
        _write_rule(
            tmp_path,
            "rule.json",
            _rule_payload(
                rule_id="jmes-rule",
                host_patterns=["media.example"],
                jmes_extraction_rules=[
                    {"expression": "video.sources[0].url", "targetField": "SourceUrl"}
                ],
            ),
        )
        html = b"""
        <html><head>
        <script type="application/ld+json">
        {"video": {"sources": [{"url": "https://cdn.example.com/embedded.mp4"}]}}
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
                loader = SiteRuleLoader(root=tmp_path)
                analyzer = DeclarativeRuleAnalyzer(
                    client, _policy("media.example"), WorkerLimits(), loader
                )
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in analyzer.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "candidate"
        assert evidence_list[0].fields["sourceUrl"] == "https://cdn.example.com/embedded.mp4"

    @pytest.mark.asyncio()
    async def test_no_matching_rule_yields_nothing_without_raising(self, tmp_path: Path) -> None:
        _write_rule(
            tmp_path,
            "rule.json",
            _rule_payload(
                rule_id="other-host-rule",
                host_patterns=["other.example"],
                css_extraction_rules=[_CSS_RULE],
            ),
        )
        async with create_http_client(timeout_seconds=5) as client:
            loader = SiteRuleLoader(root=tmp_path)
            analyzer = DeclarativeRuleAnalyzer(
                client, _policy("media.example"), WorkerLimits(), loader
            )
            context = _make_context("https://media.example/page")
            evidence_list = [e async for e in analyzer.analyze(context)]

        assert evidence_list == []

    @pytest.mark.asyncio()
    async def test_css_selector_matches_nothing_yields_no_candidate(self, tmp_path: Path) -> None:
        _write_rule(
            tmp_path,
            "rule.json",
            _rule_payload(
                rule_id="css-rule",
                host_patterns=["media.example"],
                css_extraction_rules=[_CSS_RULE],
            ),
        )
        html = b"<html><body><p>No media here.</p></body></html>"
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                loader = SiteRuleLoader(root=tmp_path)
                analyzer = DeclarativeRuleAnalyzer(
                    client, _policy("media.example"), WorkerLimits(), loader
                )
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in analyzer.analyze(context)]

        assert evidence_list == []

    @pytest.mark.asyncio()
    async def test_fetch_failure_surfaces_as_engine_failure_and_does_not_raise(
        self, tmp_path: Path
    ) -> None:
        _write_rule(
            tmp_path,
            "rule.json",
            _rule_payload(
                rule_id="css-rule",
                host_patterns=["media.example"],
                css_extraction_rules=[_CSS_RULE],
            ),
        )
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/octet-stream"},
                    content=b"binary",
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                loader = SiteRuleLoader(root=tmp_path)
                analyzer = DeclarativeRuleAnalyzer(
                    client, _policy("media.example"), WorkerLimits(), loader
                )
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in analyzer.analyze(context)]

        assert len(evidence_list) == 1
        assert evidence_list[0].kind == "engine.failure"
        assert evidence_list[0].fields["exceptionType"] == "FetchRejected"

    @pytest.mark.asyncio()
    async def test_non_absolute_extracted_url_is_not_turned_into_candidate(
        self, tmp_path: Path
    ) -> None:
        _write_rule(
            tmp_path,
            "rule.json",
            _rule_payload(
                rule_id="css-rule",
                host_patterns=["media.example"],
                css_extraction_rules=[_CSS_RULE],
            ),
        )
        html = b"""
        <html><body>
        <video><source src="/relative/video.mp4" type="video/mp4"></video>
        </body></html>
        """
        with respx.mock(assert_all_called=True) as router:
            router.get("https://media.example/page").mock(
                return_value=httpx.Response(
                    200, headers={"content-type": "text/html"}, content=html
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                loader = SiteRuleLoader(root=tmp_path)
                analyzer = DeclarativeRuleAnalyzer(
                    client, _policy("media.example"), WorkerLimits(), loader
                )
                context = _make_context("https://media.example/page")
                evidence_list = [e async for e in analyzer.analyze(context)]

        assert evidence_list == []
