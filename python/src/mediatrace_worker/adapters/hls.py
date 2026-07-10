from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import cast

import httpx
import m3u8
from m3u8 import Key
from pydantic import HttpUrl, ValidationError

from mediatrace_worker.adapters.base import BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.fetch import FetchRejected, bounded_fetch
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected

_HLS_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "application/vnd.apple.mpegurl",
        "application/x-mpegurl",
        "audio/mpegurl",
        "audio/x-mpegurl",
        # some origin servers serve m3u8 manifests as text/plain
        "text/plain",
    }
)


class HlsAdapter(BaseAnalyzerAdapter):
    adapter_id = "hls"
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
        self._capabilities = frozenset({"hls", "variants", "media-groups", "protection-signal"})

    async def analyze(
        self,
        context: AnalyzerContext,
    ) -> AsyncIterator[AnalyzerEvidence]:
        try:
            result = await bounded_fetch(
                self._client,
                str(context.pageUrl),
                policy=self._policy,
                max_bytes=self._limits.maxManifestBytes,
                max_redirects=self._limits.maxRedirects,
                allowed_content_types=_HLS_CONTENT_TYPES,
            )
        except (FetchRejected, NetworkTargetRejected) as exc:
            yield self.error_to_evidence(self.normalize_error(exc))
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield self.error_to_evidence(self.normalize_error(exc))
            return

        text = result.body.decode("utf-8", errors="replace")
        try:
            playlist = m3u8.loads(text, uri=result.finalUrl)
            evidence_list = self._normalize_playlist(playlist, result.finalUrl)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            yield self.error_to_evidence(self.normalize_error(exc))
            return

        for evidence in evidence_list:
            yield evidence

    def _normalize_playlist(
        self,
        playlist: m3u8.M3U8,
        manifest_url: str,
    ) -> list[AnalyzerEvidence]:
        limit = self._limits.maxCandidates
        evidence: list[AnalyzerEvidence] = []
        active_keys = self._active_keys(playlist)
        protected = bool(active_keys)

        if playlist.is_variant:
            for candidate in self._variant_candidates(playlist, manifest_url, protected):
                if len(evidence) >= limit:
                    return evidence
                evidence.append(self.candidate_to_evidence(candidate))
        else:
            leaf_candidate = self._leaf_candidate(playlist, manifest_url, protected)
            if leaf_candidate is not None and len(evidence) < limit:
                evidence.append(self.candidate_to_evidence(leaf_candidate))

        for media_candidate in self._media_group_candidates(playlist, manifest_url):
            if len(evidence) >= limit:
                return evidence
            evidence.append(self.candidate_to_evidence(media_candidate))

        for protection_evidence in self._protection_evidence(active_keys):
            if len(evidence) >= limit:
                return evidence
            evidence.append(protection_evidence)

        return evidence

    def _variant_candidates(
        self,
        playlist: m3u8.M3U8,
        manifest_url: str,
        protected: bool,
    ) -> list[MediaCandidate]:
        candidates: list[MediaCandidate] = []
        for variant in playlist.playlists:
            variant_uri = variant.absolute_uri
            if not variant_uri:
                continue
            stream_info = variant.stream_info
            resolution = stream_info.resolution
            width = resolution[0] if resolution else None
            height = resolution[1] if resolution else None
            quality = f"{width}x{height}" if resolution else None
            try:
                candidate = MediaCandidate(
                    sourceUrl=HttpUrl(variant_uri),
                    manifestUrl=HttpUrl(manifest_url),
                    mediaType="hls",
                    engine=self.adapter_id,
                    quality=quality,
                    width=width,
                    height=height,
                    codec=stream_info.codecs,
                    bandwidth=stream_info.bandwidth,
                    protected=protected,
                    metadata={
                        "audioGroupId": stream_info.audio,
                        "subtitlesGroupId": stream_info.subtitles,
                        "videoGroupId": stream_info.video,
                        "frameRate": stream_info.frame_rate,
                        "averageBandwidth": stream_info.average_bandwidth,
                    },
                )
            except ValidationError:
                continue
            candidates.append(candidate)
        return candidates

    def _leaf_candidate(
        self,
        playlist: m3u8.M3U8,
        manifest_url: str,
        protected: bool,
    ) -> MediaCandidate | None:
        try:
            return MediaCandidate(
                sourceUrl=HttpUrl(manifest_url),
                mediaType="hls",
                engine=self.adapter_id,
                protected=protected,
                metadata={
                    "live": not bool(playlist.is_endlist),
                    "segmentCount": len(playlist.segments),
                    "targetDuration": playlist.target_duration,
                    "playlistType": playlist.playlist_type,
                },
            )
        except ValidationError:
            return None

    def _media_group_candidates(
        self,
        playlist: m3u8.M3U8,
        manifest_url: str,
    ) -> list[MediaCandidate]:
        candidates: list[MediaCandidate] = []
        for entry in playlist.media:
            if not entry.uri:
                continue
            absolute_uri = entry.absolute_uri
            if not absolute_uri:
                continue
            try:
                candidate = MediaCandidate(
                    sourceUrl=HttpUrl(absolute_uri),
                    manifestUrl=HttpUrl(manifest_url),
                    mediaType="hls",
                    engine=self.adapter_id,
                    language=entry.language,
                    metadata={
                        "groupId": entry.group_id,
                        "type": entry.type,
                        "name": entry.name,
                        "default": entry.default,
                        "autoselect": entry.autoselect,
                    },
                )
            except ValidationError:
                continue
            candidates.append(candidate)
        return candidates

    def _active_keys(self, playlist: m3u8.M3U8) -> list[Key]:
        # m3u8's M3U8.keys attribute is statically inferred by pyright as
        # `list[Key]`, but the installed library (m3u8==6.0.0) actually stores
        # a bare `None` entry whenever no EXT-X-KEY tag preceded the first
        # segment (confirmed empirically: a playlist with zero key tags
        # produces `.keys == [None]`; model.py builds the list as
        # `Key(...) if params else None`). Pyright's source-based inference
        # misses that branch, so the cast below restores the real runtime
        # type before filtering it defensively.
        raw_keys = cast("list[Key | None]", playlist.keys)
        active: list[Key] = []
        seen: set[tuple[str | None, str | None, str | None]] = set()
        for key in raw_keys:
            if key is None or key.method == "NONE":
                # METHOD=NONE is an explicit key-state reset, not a protection signal.
                continue
            identity = (key.method, key.keyformat, key.keyformatversions)
            if identity in seen:
                continue
            seen.add(identity)
            active.append(key)
        return active

    def _protection_evidence(self, active_keys: list[Key]) -> list[AnalyzerEvidence]:
        # Security boundary: only the method/keyformat metadata is ever recorded here.
        # The key's `.uri` is intentionally never read from `Key` objects anywhere in
        # this adapter, and must never be added to these fields or fetched.
        return [
            AnalyzerEvidence(
                engine=self.adapter_id,
                kind="protection.signal",
                fields={
                    "method": key.method,
                    "keyformat": key.keyformat,
                    "keyformatVersions": key.keyformatversions,
                },
            )
            for key in active_keys
        ]
