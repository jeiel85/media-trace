from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, cast

import yt_dlp
from pydantic import HttpUrl
from yt_dlp.utils import DownloadError, ExtractorError

from mediatrace_worker.adapters.base import AdapterError, BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected


class YtDlpAdapter(BaseAnalyzerAdapter):
    adapter_id = "yt-dlp"
    host_patterns: tuple[str, ...] = ()

    def __init__(self, policy: NetworkTargetPolicy) -> None:
        super().__init__()
        self._policy = policy
        self._capabilities = frozenset({"hls", "dash", "metadata", "subtitles", "formats"})

    def _build_options(self, context: AnalyzerContext) -> dict[str, Any]:
        return {
            "skip_download": True,
            "noplaylist": True,
            "ignoreconfig": True,
            "quiet": True,
            "no_warnings": False,
            "extract_flat": False,
            "socket_timeout": 30,
        }

    def _normalize_info(
        self,
        raw: dict[str, Any],
        context: AnalyzerContext,
    ) -> list[MediaCandidate]:
        candidates: list[MediaCandidate] = []
        webpage_url = raw.get("webpage_url") or raw.get("url") or str(context.pageUrl)
        source_url = raw.get("original_url", webpage_url)
        extractor_key = raw.get("extractor_key")
        formats: list[dict[str, Any]] = raw.get("formats") or []

        manifest_url = raw.get("manifest_url")
        if raw.get("url") and not formats:
            candidates.append(
                MediaCandidate(
                    sourceUrl=HttpUrl(source_url),
                    manifestUrl=HttpUrl(manifest_url) if manifest_url else None,
                    mediaType=raw.get("format", "unknown"),
                    engine=self.adapter_id,
                    quality=raw.get("format_note"),
                    width=raw.get("width"),
                    height=raw.get("height"),
                    codec=raw.get("vcodec"),
                    bandwidth=raw.get("tbr"),
                    language=raw.get("language"),
                    formatId=raw.get("format_id"),
                    extractorKey=extractor_key,
                    protected=bool(raw.get("drm")),
                    metadata={
                        "title": raw.get("title"),
                        "duration": raw.get("duration"),
                        "uploader": raw.get("uploader"),
                    },
                )
            )

        for fmt in formats:
            url = fmt.get("url")
            if not url:
                continue
            fmt_manifest_url = fmt.get("manifest_url")
            candidates.append(
                MediaCandidate(
                    sourceUrl=HttpUrl(url),
                    manifestUrl=HttpUrl(fmt_manifest_url) if fmt_manifest_url else None,
                    mediaType=fmt.get("format", "unknown"),
                    engine=self.adapter_id,
                    quality=fmt.get("format_note"),
                    width=fmt.get("width"),
                    height=fmt.get("height"),
                    codec=fmt.get("vcodec") or fmt.get("acodec"),
                    bandwidth=fmt.get("abr"),
                    language=fmt.get("language"),
                    formatId=fmt.get("format_id"),
                    extractorKey=extractor_key,
                    protected=bool(fmt.get("drm")),
                    metadata={
                        "filesize": fmt.get("filesize"),
                        "filesize_approx": fmt.get("filesize_approx"),
                        "ext": fmt.get("ext"),
                        "fps": fmt.get("fps"),
                        "tbr": fmt.get("tbr"),
                    },
                )
            )

        if not candidates:
            candidates.append(
                MediaCandidate(
                    sourceUrl=HttpUrl(webpage_url),
                    mediaType="unknown",
                    engine=self.adapter_id,
                    extractorKey=extractor_key,
                    metadata={
                        "title": raw.get("title"),
                        "description": raw.get("description"),
                    },
                )
            )

        return candidates

    def _normalize_subtitles(self, raw: dict[str, Any]) -> list[AnalyzerEvidence]:
        evidence: list[AnalyzerEvidence] = []
        for kind, is_automatic in (("subtitles", False), ("automatic_captions", True)):
            tracks_value = raw.get(kind)
            if not isinstance(tracks_value, dict):
                continue
            tracks = cast("dict[str, Any]", tracks_value)
            for language, entries_value in tracks.items():
                if not isinstance(entries_value, list):
                    continue
                entries = cast("list[Any]", entries_value)
                for entry in entries:
                    entry_dict = cast(
                        "dict[str, Any] | None", entry if isinstance(entry, dict) else None
                    )
                    url = entry_dict.get("url") if entry_dict is not None else None
                    if not url:
                        continue
                    evidence.append(
                        AnalyzerEvidence(
                            engine=self.adapter_id,
                            kind="subtitle",
                            safeUrl=url,
                            fields={
                                "language": language,
                                "ext": entry_dict.get("ext") if entry_dict is not None else None,
                                "name": entry_dict.get("name") if entry_dict is not None else None,
                                "automatic": is_automatic,
                            },
                        )
                    )
        return evidence

    async def analyze(
        self,
        context: AnalyzerContext,
    ) -> AsyncIterator[AnalyzerEvidence]:
        # yt-dlp performs its own internal HTTP requests that this validation cannot
        # mediate per-request; this is the one interceptable request (the top-level
        # page URL yt-dlp is launched against) and matches the same re-resolve-before-
        # use check every other engine performs (38-private-v1-security-baseline.md
        # section 3, item 6).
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

        options = self._build_options(context)
        try:
            with yt_dlp.YoutubeDL(cast(Any, options)) as ydl:
                raw = cast(
                    "dict[str, Any] | None",
                    await asyncio.to_thread(ydl.extract_info, str(context.pageUrl), download=False),
                )
                if raw is None:
                    yield self.error_to_evidence(
                        AdapterError(
                            engine=self.adapter_id,
                            errorType="NoInfo",
                            message="yt-dlp returned no information",
                            recoverable=True,
                        )
                    )
                    return
                # yt-dlp's sanitize_info is typed against a private, unstubbed _InfoDict
                # TypedDict with no public constructor path for a dict built from application
                # code; the codebase treats info dicts as loosely-typed data by design.
                safe = cast("dict[str, Any]", ydl.sanitize_info(raw))  # pyright: ignore[reportArgumentType]
                for candidate in self._normalize_info(safe, context):
                    yield self.candidate_to_evidence(candidate)
                for subtitle_evidence in self._normalize_subtitles(safe):
                    yield subtitle_evidence
        except DownloadError as exc:
            error = self.normalize_error(exc)
            if "Unsupported" in str(exc) or "is not a valid URL" in str(exc):
                error = AdapterError(
                    engine=self.adapter_id,
                    errorType="UnsupportedExtractor",
                    message=str(exc)[:500],
                    recoverable=True,
                )
            yield self.error_to_evidence(error)
        except ExtractorError as exc:
            yield self.error_to_evidence(
                AdapterError(
                    engine=self.adapter_id,
                    errorType="ExtractorError",
                    message=str(exc)[:500],
                    recoverable=True,
                )
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield self.error_to_evidence(self.normalize_error(exc))
