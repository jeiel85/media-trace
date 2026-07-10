from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, cast
from urllib.parse import urljoin

import httpx
from pydantic import HttpUrl
from selectolax.lexbor import LexborHTMLParser

from mediatrace_worker.adapters.base import BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.fetch import FetchRejected, bounded_fetch
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected

_HTML_CONTENT_TYPES: frozenset[str] = frozenset({"text/html", "application/xhtml+xml"})
_JSONLD_VIDEO_AUDIO_TYPES: frozenset[str] = frozenset({"VideoObject", "AudioObject"})
_OG_VIDEO_PROPERTIES: tuple[str, ...] = ("og:video", "og:video:url", "og:video:secure_url")


class StaticHtmlAnalyzer(BaseAnalyzerAdapter):
    adapter_id = "static-html"
    host_patterns: tuple[str, ...] = ()

    def __init__(
        self,
        client: httpx.AsyncClient,
        policy: NetworkTargetPolicy,
        limits: WorkerLimits,
    ) -> None:
        super().__init__()
        self._client = client
        self._policy = policy
        self._limits = limits
        self._capabilities = frozenset({"static_html", "jsonld", "opengraph", "media_tags"})

    async def analyze(
        self,
        context: AnalyzerContext,
    ) -> AsyncIterator[AnalyzerEvidence]:
        try:
            result = await bounded_fetch(
                self._client,
                str(context.pageUrl),
                policy=self._policy,
                max_bytes=self._limits.maxHtmlBytes,
                max_redirects=self._limits.maxRedirects,
                allowed_content_types=_HTML_CONTENT_TYPES,
            )
            parser = LexborHTMLParser(result.body)
            candidates: list[MediaCandidate] = [
                *self._extract_media_tags(parser, result.finalUrl),
                *self._extract_json_ld(parser, result.finalUrl),
                *self._extract_open_graph(parser, result.finalUrl),
            ]
            max_candidates = self._limits.maxCandidates
            for candidate in candidates[:max_candidates]:
                yield self.candidate_to_evidence(candidate)
        except (FetchRejected, NetworkTargetRejected) as exc:
            yield self.error_to_evidence(self.normalize_error(exc))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield self.error_to_evidence(self.normalize_error(exc))

    def _extract_media_tags(
        self,
        parser: LexborHTMLParser,
        final_url: str,
    ) -> list[MediaCandidate]:
        candidates: list[MediaCandidate] = []
        for node in parser.css("video, audio"):
            src = node.attributes.get("src")
            if src:
                candidates.append(self._media_tag_candidate(src, None, final_url))
            for source_node in node.css("source"):
                source_src = source_node.attributes.get("src")
                if not source_src:
                    continue
                media_type = source_node.attributes.get("type")
                candidates.append(self._media_tag_candidate(source_src, media_type, final_url))
        return candidates

    def _media_tag_candidate(
        self,
        url: str,
        media_type: str | None,
        base_url: str,
    ) -> MediaCandidate:
        resolved = urljoin(base_url, url)
        return MediaCandidate(
            sourceUrl=HttpUrl(resolved),
            mediaType=media_type or "unknown",
            engine=self.adapter_id,
        )

    def _extract_json_ld(
        self,
        parser: LexborHTMLParser,
        final_url: str,
    ) -> list[MediaCandidate]:
        candidates: list[MediaCandidate] = []
        for node in parser.css('script[type="application/ld+json"]'):
            text = node.text()
            if not text or len(text) > self._limits.maxJsonBytes:
                continue
            try:
                data = json.loads(text)
            except ValueError:
                continue
            for entry in self._iter_jsonld_objects(data):
                candidate = self._jsonld_to_candidate(entry, final_url)
                if candidate is not None:
                    candidates.append(candidate)
        return candidates

    def _iter_jsonld_objects(self, data: Any) -> list[dict[str, Any]]:
        if isinstance(data, dict):
            return [cast("dict[str, Any]", data)]
        if isinstance(data, list):
            items = cast("list[Any]", data)
            return [item for item in items if isinstance(item, dict)]
        return []

    def _jsonld_to_candidate(
        self,
        entry: dict[str, Any],
        final_url: str,
    ) -> MediaCandidate | None:
        type_value = entry.get("@type")
        types: list[str]
        if isinstance(type_value, str):
            types = [type_value]
        elif isinstance(type_value, list):
            raw_types = cast("list[Any]", type_value)
            types = [item for item in raw_types if isinstance(item, str)]
        else:
            types = []
        matched_types = _JSONLD_VIDEO_AUDIO_TYPES.intersection(types)
        if not matched_types:
            return None

        content_url = entry.get("contentUrl")
        embed_url = entry.get("embedUrl")
        url_value: str | None = None
        if isinstance(content_url, str) and content_url:
            url_value = content_url
        elif isinstance(embed_url, str) and embed_url:
            url_value = embed_url
        if url_value is None:
            return None
        resolved = urljoin(final_url, url_value)

        metadata: dict[str, Any] = {}
        name = entry.get("name")
        if isinstance(name, str):
            metadata["name"] = name
        description = entry.get("description")
        if isinstance(description, str):
            metadata["description"] = description
        duration = entry.get("duration")
        if isinstance(duration, str):
            metadata["duration"] = duration

        media_type = "video" if "VideoObject" in matched_types else "audio"
        return MediaCandidate(
            sourceUrl=HttpUrl(resolved),
            mediaType=media_type,
            engine=self.adapter_id,
            metadata=metadata,
        )

    def _extract_open_graph(
        self,
        parser: LexborHTMLParser,
        final_url: str,
    ) -> list[MediaCandidate]:
        seen: set[str] = set()
        candidates: list[MediaCandidate] = []
        for prop in _OG_VIDEO_PROPERTIES:
            for node in parser.css(f'meta[property="{prop}"]'):
                content = node.attributes.get("content")
                if not content:
                    continue
                resolved = urljoin(final_url, content)
                if resolved in seen:
                    continue
                seen.add(resolved)
                candidates.append(
                    MediaCandidate(
                        sourceUrl=HttpUrl(resolved),
                        mediaType="unknown",
                        engine=self.adapter_id,
                        metadata={"ogProperty": prop},
                    )
                )
        return candidates


__all__ = ["StaticHtmlAnalyzer"]
