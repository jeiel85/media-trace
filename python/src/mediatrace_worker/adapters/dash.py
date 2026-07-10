from __future__ import annotations

import asyncio
import datetime
from collections.abc import AsyncIterator
from typing import Any
from xml.etree.ElementTree import Element, ParseError

import defusedxml.ElementTree as defused_et
import httpx
import isodate
from defusedxml.common import DefusedXmlException
from pydantic import HttpUrl

from mediatrace_worker.adapters.base import AdapterError, BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.fetch import FetchRejected, bounded_fetch
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected

# DASH/MPD documents are untrusted external content. defusedxml's own documentation
# advises against defusedxml.lxml (its entity-blocking is unreliable at the C level) and
# recommends the stdlib-ElementTree-based defusedxml.ElementTree instead, which disables
# DTDs/external entities/network resolution by construction. That is a deliberate
# deviation from a literal "lxml/defusedxml" reading of the design blueprint.
DASH_MANIFEST_CONTENT_TYPES: frozenset[str] = frozenset(
    {"application/dash+xml", "text/xml", "application/xml"}
)


def _local_name(tag: str) -> str:
    """Strip a Clark-notation namespace prefix ("{uri}Name" -> "Name").

    MPD documents are namespaced (e.g. "{urn:mpeg:dash:schema:mpd:2011}Period"). Comparing
    only the local part keeps this adapter working across MPD profile/namespace variants
    (and documents that omit the namespace entirely) without hardcoding one namespace URI
    for untrusted external content.
    """
    if tag.startswith("{"):
        return tag.rsplit("}", 1)[-1]
    return tag


def _children(element: Element, local_name: str) -> list[Element]:
    return [child for child in element if _local_name(child.tag) == local_name]


def _int_attr(element: Element, name: str) -> int | None:
    value = element.get(name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _duration_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        # isodate ships no type stubs/py.typed marker; its parse_duration parameter is
        # untyped in source, which taints pyright's inferred member type even though the
        # runtime call below is a plain positional str argument.
        parsed = isodate.parse_duration(value)  # pyright: ignore[reportUnknownMemberType]
    except (isodate.ISO8601Error, ValueError):
        return None
    if isinstance(parsed, datetime.timedelta | isodate.Duration):
        try:
            return float(parsed.total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None
    return None


class DashAdapter(BaseAnalyzerAdapter):
    adapter_id = "dash"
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
        self._capabilities = frozenset({"dash"})

    def _protection_evidence(self, elements: list[Element]) -> list[AnalyzerEvidence]:
        return [
            AnalyzerEvidence(
                engine=self.adapter_id,
                kind="protection.signal",
                fields={
                    "schemeIdUri": element.get("schemeIdUri"),
                    "value": element.get("value"),
                },
            )
            for element in elements
        ]

    def _map_representation(
        self,
        *,
        representation: Element,
        adaptation_mime: str | None,
        adaptation_codec: str | None,
        adaptation_lang: str | None,
        adaptation_protected: bool,
        period_id: str | None,
        adaptation_id: str | None,
        manifest_type: str,
        duration_seconds: float | None,
        manifest_url: HttpUrl,
    ) -> tuple[MediaCandidate, list[AnalyzerEvidence]]:
        protection_elements = _children(representation, "ContentProtection")
        protection_evidence = self._protection_evidence(protection_elements)
        representation_protected = bool(protection_elements)

        media_type = representation.get("mimeType") or adaptation_mime or "dash"
        codec = representation.get("codecs") or adaptation_codec
        frame_rate = representation.get("frameRate")

        metadata: dict[str, Any] = {"manifestType": manifest_type}
        if period_id is not None:
            metadata["periodId"] = period_id
        if adaptation_id is not None:
            metadata["adaptationSetId"] = adaptation_id
        if frame_rate is not None:
            metadata["frameRate"] = frame_rate
        if duration_seconds is not None:
            metadata["mediaPresentationDurationSeconds"] = duration_seconds

        candidate = MediaCandidate(
            sourceUrl=manifest_url,
            manifestUrl=manifest_url,
            mediaType=media_type,
            engine=self.adapter_id,
            codec=codec,
            bandwidth=_int_attr(representation, "bandwidth"),
            width=_int_attr(representation, "width"),
            height=_int_attr(representation, "height"),
            language=adaptation_lang,
            formatId=representation.get("id"),
            protected=adaptation_protected or representation_protected,
            metadata=metadata,
        )
        return candidate, protection_evidence

    async def analyze(
        self,
        context: AnalyzerContext,
    ) -> AsyncIterator[AnalyzerEvidence]:
        url = str(context.pageUrl)
        try:
            result = await bounded_fetch(
                self._client,
                url,
                policy=self._policy,
                max_bytes=self._limits.maxManifestBytes,
                max_redirects=self._limits.maxRedirects,
                allowed_content_types=DASH_MANIFEST_CONTENT_TYPES,
            )
        except FetchRejected as exc:
            yield self.error_to_evidence(
                AdapterError(
                    engine=self.adapter_id,
                    errorType="FetchRejected",
                    message=str(exc)[:500],
                )
            )
            return
        except NetworkTargetRejected as exc:
            yield self.error_to_evidence(
                AdapterError(
                    engine=self.adapter_id,
                    errorType="NetworkTargetRejected",
                    message=str(exc)[:500],
                )
            )
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield self.error_to_evidence(self.normalize_error(exc))
            return

        try:
            root = defused_et.fromstring(result.body)
        except (ParseError, DefusedXmlException) as exc:
            yield self.error_to_evidence(
                AdapterError(
                    engine=self.adapter_id,
                    errorType=type(exc).__name__,
                    message=str(exc)[:500],
                )
            )
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Untrusted document parsing must never crash the analyzer.
            yield self.error_to_evidence(self.normalize_error(exc))
            return

        if _local_name(root.tag) != "MPD":
            yield self.error_to_evidence(
                AdapterError(
                    engine=self.adapter_id,
                    errorType="UnexpectedRootElement",
                    message=f"expected MPD root element, got {_local_name(root.tag)!r}",
                )
            )
            return

        manifest_url = HttpUrl(result.finalUrl)
        manifest_type = root.get("type") or "static"
        duration_seconds = _duration_seconds(root.get("mediaPresentationDuration"))

        max_candidates = self._limits.maxCandidates
        emitted = 0

        for period in _children(root, "Period"):
            period_id = period.get("id")
            for adaptation_set in _children(period, "AdaptationSet"):
                adaptation_protection_elements = _children(adaptation_set, "ContentProtection")
                for evidence in self._protection_evidence(adaptation_protection_elements):
                    yield evidence
                adaptation_protected = bool(adaptation_protection_elements)
                adaptation_id = adaptation_set.get("id")
                adaptation_mime = adaptation_set.get("mimeType")
                adaptation_codec = adaptation_set.get("codecs")
                adaptation_lang = adaptation_set.get("lang")

                for representation in _children(adaptation_set, "Representation"):
                    if emitted >= max_candidates:
                        return
                    mapped: tuple[MediaCandidate, list[AnalyzerEvidence]] | None = None
                    try:
                        mapped = self._map_representation(
                            representation=representation,
                            adaptation_mime=adaptation_mime,
                            adaptation_codec=adaptation_codec,
                            adaptation_lang=adaptation_lang,
                            adaptation_protected=adaptation_protected,
                            period_id=period_id,
                            adaptation_id=adaptation_id,
                            manifest_type=manifest_type,
                            duration_seconds=duration_seconds,
                            manifest_url=manifest_url,
                        )
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        # A single malformed Representation must not abort the manifest scan.
                        mapped = None
                    if mapped is None:
                        continue
                    candidate, protection_evidence = mapped
                    for evidence in protection_evidence:
                        yield evidence
                    yield self.candidate_to_evidence(candidate)
                    emitted += 1
