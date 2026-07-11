from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from typing import cast

import streamlink
from pydantic import HttpUrl

# "streamlink.stream" (accessed as an attribute of the "streamlink" package) is routed
# through a deprecated dynamic __getattr__ shim (see streamlink/stream/__init__.py) that
# pyright cannot resolve; importing the concrete classes directly from their defining
# submodules gives the same runtime objects without that stub gap or the deprecation
# warning the shim emits on every attribute access.
from streamlink.stream.dash.dash import DASHStream
from streamlink.stream.hls.hls import HLSStream
from streamlink.stream.http import HTTPStream
from streamlink.stream.stream import Stream

from mediatrace_worker.adapters.base import AdapterError, BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected


class StreamlinkAdapter(BaseAnalyzerAdapter):
    adapter_id = "streamlink"
    host_patterns: tuple[str, ...] = ()

    def __init__(self, policy: NetworkTargetPolicy) -> None:
        super().__init__()
        self._policy = policy
        self._capabilities = frozenset({"hls", "streams", "live"})

    def _normalize_streams(
        self,
        streams: Mapping[str, Stream],
        context: AnalyzerContext,
    ) -> list[MediaCandidate]:
        candidates: list[MediaCandidate] = []
        for quality_name, stream_obj in streams.items():
            # DASHStream (unlike HTTPStream/HLSStream) declares no `.url` attribute;
            # accessing it here preserves the existing runtime behavior of raising
            # AttributeError for such streams, which the caller's try/except turns
            # into a generic engine-failure evidence entry.
            stream_url = cast(
                str,
                stream_obj.url,  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
            )
            if not stream_url:
                continue
            plugin_name = getattr(stream_obj, "plugin", None)
            media_type = "unknown"
            if isinstance(stream_obj, HLSStream):
                media_type = "hls"
            elif isinstance(stream_obj, HTTPStream):
                media_type = "http"
            elif isinstance(stream_obj, DASHStream):
                media_type = "dash"
            candidates.append(
                MediaCandidate(
                    sourceUrl=HttpUrl(stream_url),
                    mediaType=media_type,
                    engine=self.adapter_id,
                    quality=quality_name,
                    extractorKey=plugin_name,
                    metadata={
                        "quality_name": quality_name,
                        "stream_type": type(stream_obj).__name__,
                    },
                )
            )
        return candidates

    async def analyze(
        self,
        context: AnalyzerContext,
    ) -> AsyncIterator[AnalyzerEvidence]:
        # streamlink performs its own internal HTTP requests that this validation
        # cannot mediate per-request; this is the one interceptable request (the
        # top-level page URL streamlink is launched against).
        try:
            await self._policy.validate_url(str(context.pageUrl))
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
            # A DNS resolution failure (socket.gaierror) or other transport error
            # inside validate_url isn't a NetworkTargetRejected - without this fallback
            # it would propagate out of this adapter's per-adapter isolation, matching
            # the same broad-except pattern hls.py/dash.py/static_html.py already use
            # around their own policy-mediated fetch calls.
            yield self.error_to_evidence(self.normalize_error(exc))
            return

        try:
            # streamlink's package __init__ imports Streamlink from streamlink.session
            # without listing it in __all__; this is still the real public session class.
            session = streamlink.Streamlink()  # pyright: ignore[reportPrivateImportUsage]
            # Streamlink.streams()'s **params is unannotated in the installed stub, which
            # taints the inferred signature even though this call passes only a URL.
            streams = await asyncio.to_thread(
                session.streams,  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
                str(context.pageUrl),
            )
            if not streams:
                yield self.error_to_evidence(
                    AdapterError(
                        engine=self.adapter_id,
                        errorType="NoStreams",
                        message="streamlink returned no streams",
                        recoverable=True,
                    )
                )
                return
            for candidate in self._normalize_streams(streams, context):
                yield self.candidate_to_evidence(candidate)
        except streamlink.NoPluginError as exc:  # pyright: ignore[reportPrivateImportUsage]
            yield self.error_to_evidence(
                AdapterError(
                    engine=self.adapter_id,
                    errorType="NoPlugin",
                    message=str(exc)[:500],
                    recoverable=True,
                )
            )
        except streamlink.PluginError as exc:  # pyright: ignore[reportPrivateImportUsage]
            yield self.error_to_evidence(
                AdapterError(
                    engine=self.adapter_id,
                    errorType="PluginError",
                    message=str(exc)[:500],
                    recoverable=True,
                )
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield self.error_to_evidence(self.normalize_error(exc))
