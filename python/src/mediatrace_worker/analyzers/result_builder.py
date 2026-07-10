from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.format_compat import estimate_size_bytes
from mediatrace_worker.analyzers.protection_gate import PROTECTION_NONE
from mediatrace_worker.analyzers.scoring import ScoredCandidate
from mediatrace_worker.security.redaction import redact_url

CONTRACT_VERSION = 1

# analyzers/base.py adapter_id -> AnalysisResultV1 StageRun.analyzer enum value
# (contracts/analysis-result-v1.schema.json's stageRun.analyzer enum).
_ANALYZER_ENUM_BY_ADAPTER_ID: dict[str, str] = {
    "yt-dlp": "YtDlp",
    "streamlink": "Streamlink",
    "static-html": "Static",
    "browser": "Browser",
    "hls": "Manifest",
    "dash": "Manifest",
}


@dataclass(frozen=True, slots=True)
class StageRun:
    analyzer: str
    outcome: str
    started_at_utc: datetime
    elapsed_ms: int
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "analyzer": self.analyzer,
            "outcome": self.outcome,
            "startedAtUtc": self.started_at_utc.isoformat().replace("+00:00", "Z"),
            "elapsedMs": self.elapsed_ms,
            "errorCode": self.error_code,
        }


def analyzer_enum_for(adapter_id: str) -> str:
    return _ANALYZER_ENUM_BY_ADAPTER_ID.get(adapter_id, "SiteAdapter")


def _source_type(primary: MediaCandidate) -> str:
    """Best-effort mapping to AnalysisResultV1's candidate.sourceType enum.

    MediaCandidate does not carry an explicit sourceType concept, so this infers one
    from engine and the metadata shape each adapter is known to populate (see
    adapters/hls.py's _variant_candidates/_leaf_candidate and adapters/dash.py). This
    is a v1 heuristic, not a guaranteed-exact classification.
    """
    if primary.engine == "hls":
        if "audioGroupId" in primary.metadata or "videoGroupId" in primary.metadata:
            return "HlsMaster"
        if "segmentCount" in primary.metadata:
            return "HlsMedia"
        return "HlsMaster"
    if primary.engine == "dash":
        return "DashManifest"
    if primary.engine in ("yt-dlp", "streamlink"):
        return "DirectFile"
    if primary.engine == "static-html":
        url = str(primary.sourceUrl).lower()
        if ".m3u8" in url:
            return "HlsMaster"
        if ".mpd" in url:
            return "DashManifest"
        return "Unknown"
    if primary.engine == "browser":
        return "BlobEvidence"
    return "Unknown"


def _track_kind(member: MediaCandidate) -> str:
    """Best-effort Muxed/Video/Audio classification.

    MediaCandidate has a single ``codec`` field (not separate video/audio codec
    fields), so this is necessarily approximate for genuinely separate audio+video
    representations; DASH's mediaType (inherited from its AdaptationSet's mimeType,
    e.g. "audio/mp4" vs "video/mp4") is the one reliable signal available for that
    distinction today.
    """
    media_type = (member.mediaType or "").casefold()
    if media_type.startswith("audio"):
        return "Audio"
    if media_type.startswith("video") and member.width and member.height:
        return "Video"
    return "Muxed"


def _page_duration_seconds(members: tuple[MediaCandidate, ...]) -> float | None:
    for member in members:
        duration = member.metadata.get("duration")
        if isinstance(duration, (int, float)) and duration > 0:
            return float(duration)
    return None


def _format_dict(member: MediaCandidate, *, duration_seconds: float | None) -> dict[str, Any]:
    track_kind = _track_kind(member)
    ext = member.metadata.get("ext")
    fps = member.metadata.get("fps") or member.metadata.get("frameRate")
    size_bytes = estimate_size_bytes(member, duration_seconds=duration_seconds)
    return {
        "formatKey": member.formatId or f"{member.engine}:{redact_url(str(member.sourceUrl))}",
        "trackKind": track_kind,
        "container": ext if isinstance(ext, str) else None,
        "videoCodec": member.codec if track_kind != "Audio" else None,
        "audioCodec": member.codec if track_kind in ("Audio", "Muxed") else None,
        "width": member.width if member.width and member.width >= 1 else None,
        "height": member.height if member.height and member.height >= 1 else None,
        "framesPerSecond": float(fps) if isinstance(fps, (int, float)) and fps > 0 else None,
        "bitrate": member.bandwidth if member.bandwidth and member.bandwidth >= 0 else None,
        "estimatedSizeBytes": size_bytes,
        "estimateBasis": "declared or bandwidth-derived estimate"
        if size_bytes is not None
        else None,
        "language": member.language,
        "isDefault": bool(member.metadata.get("default", False)),
        "isForced": False,
        "extractorFormatId": member.extractorKey,
    }


def _candidate_dict(
    scored: ScoredCandidate, protection_status: str, now: datetime, candidate_id: str
) -> dict[str, Any]:
    primary = scored.group.primary
    duration_seconds = _page_duration_seconds(scored.group.members)
    return {
        "id": candidate_id,
        "sourceType": _source_type(primary),
        "displayUrl": redact_url(str(primary.sourceUrl)),
        "requestUrlSecretReferenceId": None,
        "contentType": None,
        "contentLength": None,
        "requiresSession": False,
        "protectionStatus": protection_status,
        "score": scored.score,
        "evidence": [
            {
                "kind": item.kind,
                "summary": item.summary,
                "weight": item.weight,
                "safeDetail": item.safe_detail,
                "observedAtUtc": now.isoformat().replace("+00:00", "Z"),
            }
            for item in scored.evidence
        ],
        "formats": [
            _format_dict(member, duration_seconds=duration_seconds)
            for member in scored.group.members
        ],
        "subtitles": [],
        "observedAtUtc": now.isoformat().replace("+00:00", "Z"),
    }


def _page_metadata(all_members: list[MediaCandidate]) -> dict[str, Any]:
    title: str | None = None
    duration_ms: int | None = None
    is_live: bool | None = None
    for member in all_members:
        if title is None:
            candidate_title = member.metadata.get("title") or member.metadata.get("name")
            if isinstance(candidate_title, str) and candidate_title:
                title = candidate_title[:2000]
        if duration_ms is None:
            duration = member.metadata.get("duration")
            if isinstance(duration, (int, float)) and duration > 0:
                duration_ms = int(duration * 1000)
        if is_live is None and isinstance(member.metadata.get("live"), bool):
            is_live = member.metadata["live"]
    return {
        "title": title,
        "publisher": None,
        "durationMs": duration_ms,
        "thumbnailDisplayUrl": None,
        "isLive": is_live,
    }


def build_failure_error(stage_runs: list[StageRun]) -> dict[str, Any]:
    """Builds a minimal AppErrorV1-shaped dict summarizing why an analysis failed.

    v1 placeholder: the worker does not yet have a dedicated error-code taxonomy
    (a full catalog is out of scope for this goal), so this always reports the
    generic ``WRK-500`` code and puts the specific per-stage failure reasons in
    ``safeContext`` for diagnostics rather than in ``code`` itself.
    """
    context: dict[str, str] = {}
    for index, run in enumerate(stage_runs):
        if run.outcome in ("FatalFailure", "RecoverableFailure"):
            context[f"stage.{index}.{run.analyzer}"] = run.error_code or run.outcome
    if not context:
        context["reason"] = "no analyzer stage produced a usable candidate"
    return {
        "contractVersion": CONTRACT_VERSION,
        "code": "WRK-500",
        "severity": "Error",
        "userMessageKey": "error.analysis.failed",
        "safeTechnicalMessage": (
            "Analysis failed: no analyzer stage produced a usable, unprotected candidate."
        ),
        "isRetryable": True,
        "recommendedAction": "Retry",
        "safeContext": context,
    }


def build_analysis_result(
    *,
    analysis_job_id: str,
    page_url: str,
    secret_lease_id: str | None,
    state: str,
    scored_candidates: list[tuple[ScoredCandidate, str]],
    stage_runs: list[StageRun],
    tool_versions: dict[str, str],
    configuration_fingerprint: str,
    created_at_utc: datetime,
    completed_at_utc: datetime | None,
    error: dict[str, Any] | None = None,
    candidate_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Build the redacted, immutable AnalysisResultV1-shaped snapshot dict.

    ``scored_candidates`` is a list of (ScoredCandidate, protectionStatus) pairs -
    already fingerprinted (fingerprint.py), scored (scoring.py) and gated
    (protection_gate.py) by the caller. This function only maps that data onto the
    canonical wire contract; it performs no additional analysis.

    ``candidate_ids``, when given, assigns each final candidate's id up front
    (one per ``scored_candidates`` entry, same order) instead of generating it
    here - the caller (AnalysisOrchestrator) needs the id before this function
    returns, to emit a matching ``candidate.sourceUrl`` evidence event the host
    uses to mint a SecretStore reference for that exact candidate.
    """
    now = datetime.now(UTC)
    all_members = [m for scored, _status in scored_candidates for m in scored.group.members]
    ids = (
        candidate_ids
        if candidate_ids is not None
        else [str(uuid.uuid4()) for _ in scored_candidates]
    )
    candidates = [
        _candidate_dict(scored, status, now, candidate_id)
        for candidate_id, (scored, status) in zip(ids, scored_candidates, strict=True)
    ]

    unblocked = [
        (c, scored)
        for c, (scored, status) in zip(candidates, scored_candidates, strict=True)
        if status == PROTECTION_NONE
    ]
    recommended_id: str | None = None
    if unblocked:
        best = max(unblocked, key=lambda pair: pair[1].score)
        recommended_id = best[0]["id"]

    overall_protection = PROTECTION_NONE
    for _candidate, status in scored_candidates:
        if status != PROTECTION_NONE:
            overall_protection = status
            break

    return {
        "contractVersion": CONTRACT_VERSION,
        "analysisJobId": analysis_job_id,
        "retryOfAnalysisJobId": None,
        "sourcePage": {"displayUrl": redact_url(page_url), "secretReferenceId": secret_lease_id},
        "finalPage": None,
        "state": state,
        "protectionStatus": overall_protection,
        "metadata": _page_metadata(all_members),
        "stageRuns": [stage.to_dict() for stage in stage_runs],
        "candidates": candidates,
        "recommendedCandidateId": recommended_id,
        "toolVersions": tool_versions,
        "configurationFingerprint": configuration_fingerprint,
        "createdAtUtc": created_at_utc.isoformat().replace("+00:00", "Z"),
        "completedAtUtc": completed_at_utc.isoformat().replace("+00:00", "Z")
        if completed_at_utc is not None
        else None,
        "error": error,
    }
