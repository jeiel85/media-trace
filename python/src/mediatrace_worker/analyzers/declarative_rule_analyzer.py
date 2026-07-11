"""Declarative site-rule analyzer (GOAL 11, docs/design/08-site-adapter-sdk.md section 1).

Runs a bounded JSON rule's CSS/JMESPath extraction rules against one fetched page.
Deliberately implements the ``Analyzer`` protocol directly rather than subclassing
``BaseAnalyzerAdapter``: a declarative site rule is a separate, code-free, unreviewed
extension level and must never be confused with reviewed first-party adapter code.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import HttpUrl, ValidationError
from selectolax.lexbor import LexborHTMLParser

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.analyzers.css_rules import evaluate_css_selector, parse_bounded_html
from mediatrace_worker.analyzers.json_rules import (
    JsonRuleError,
    evaluate_jmespath,
    parse_bounded_json,
)
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.fetch import bounded_fetch
from mediatrace_worker.rules.loader import LoadedSiteRule, SiteRuleLoader
from mediatrace_worker.rules.models import ExtractionTargetField, SiteRule
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

_HTML_CONTENT_TYPES: frozenset[str] = frozenset({"text/html", "application/xhtml+xml"})
_JSON_LD_SELECTOR = 'script[type="application/ld+json"]'
_MAX_EXTRACTED_URL_LENGTH = 8192
ENGINE_ID = "site-rule"


def _is_absolute_http_url(value: str) -> bool:
    if not value or len(value) > _MAX_EXTRACTED_URL_LENGTH:
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def _infer_media_type(url: str) -> str:
    lowered = url.lower()
    if ".m3u8" in lowered:
        return "hls"
    if ".mpd" in lowered:
        return "dash"
    return "unknown"


class DeclarativeRuleAnalyzer:
    def __init__(
        self,
        client: httpx.AsyncClient,
        policy: NetworkTargetPolicy,
        limits: WorkerLimits,
        loader: SiteRuleLoader,
    ) -> None:
        self._client = client
        self._policy = policy
        self._limits = limits
        self._loader = loader
        self._loaded_rules: list[LoadedSiteRule] = loader.load_all()

    @property
    def id(self) -> str:
        return ENGINE_ID

    async def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        page_url = str(context.pageUrl)
        matches = self._loader.rules_for_url(self._loaded_rules, page_url)
        if not matches:
            return
        rule = matches[0]

        try:
            candidates = await self._extract_candidates(rule, page_url)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield AnalyzerEvidence(
                engine=ENGINE_ID,
                kind="engine.failure",
                fields={"exceptionType": type(exc).__name__},
            )
            return

        for candidate in candidates:
            yield AnalyzerEvidence(
                engine=ENGINE_ID, kind="candidate", fields=candidate.model_dump(mode="json")
            )

    async def _extract_candidates(self, rule: SiteRule, page_url: str) -> list[MediaCandidate]:
        result = await bounded_fetch(
            self._client,
            page_url,
            policy=self._policy,
            max_bytes=self._limits.maxHtmlBytes,
            max_redirects=self._limits.maxRedirects,
            allowed_content_types=_HTML_CONTENT_TYPES,
        )
        html_text = result.body.decode("utf-8", errors="replace")
        parser = parse_bounded_html(html_text, max_bytes=self._limits.maxHtmlBytes)

        candidates: list[MediaCandidate] = []
        for css_rule in rule.cssExtractionRules or ():
            value = evaluate_css_selector(parser, css_rule.selector, css_rule.attribute)
            candidate = self._candidate_from_value(value, css_rule.targetField)
            if candidate is not None:
                candidates.append(candidate)

        jmes_rules = rule.jmesPathExtractionRules or ()
        if jmes_rules:
            json_blobs = self._extract_json_blobs(parser)
            for jmes_rule in jmes_rules:
                value = self._first_jmespath_match(json_blobs, jmes_rule.expression)
                candidate = self._candidate_from_value(value, jmes_rule.targetField)
                if candidate is not None:
                    candidates.append(candidate)

        return candidates

    def _extract_json_blobs(self, parser: LexborHTMLParser) -> list[Any]:
        blobs: list[Any] = []
        for node in parser.css(_JSON_LD_SELECTOR):
            text = node.text()
            if not text:
                continue
            try:
                blobs.append(parse_bounded_json(text, max_bytes=self._limits.maxJsonBytes))
            except JsonRuleError:
                continue
        return blobs

    def _first_jmespath_match(self, blobs: list[Any], expression: str) -> Any:
        for blob in blobs:
            value = evaluate_jmespath(blob, expression)
            if value is not None:
                return value
        return None

    def _candidate_from_value(
        self, value: object, target_field: ExtractionTargetField
    ) -> MediaCandidate | None:
        if not isinstance(value, str) or not _is_absolute_http_url(value):
            return None
        try:
            parsed = HttpUrl(value)
        except ValidationError:
            return None
        media_type = _infer_media_type(value)
        if target_field == "ManifestUrl":
            return MediaCandidate(
                sourceUrl=parsed, manifestUrl=parsed, mediaType=media_type, engine=ENGINE_ID
            )
        return MediaCandidate(sourceUrl=parsed, mediaType=media_type, engine=ENGINE_ID)


__all__ = ["DeclarativeRuleAnalyzer"]
