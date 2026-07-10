from __future__ import annotations

from dataclasses import dataclass

from mediatrace_worker.analyzers.fingerprint import CandidateGroup
from mediatrace_worker.analyzers.protection_gate import ProtectionAssessment

# Every rule below is a small, named, independently-explainable weight - this is
# deliberately a transparent weighted-feature score (blueprint §8: "explainable
# weighted features, not an opaque ML model"), not a learned/opaque ranking.
_SCORE_MIN = -1000
_SCORE_MAX = 1000

_PURPOSE_BUILT_ENGINES = frozenset({"yt-dlp", "streamlink", "hls", "dash"})
_KNOWN_GOOD_VIDEO_CODEC_PREFIXES = ("avc1", "h264", "vp9", "vp09", "av01")

_WEIGHT_PURPOSE_BUILT_ENGINE = 150
_WEIGHT_HEURISTIC_ENGINE = 40
_WEIGHT_CROSS_ENGINE_CORROBORATION = 200
_WEIGHT_KNOWN_GOOD_CODEC = 100
_WEIGHT_HAS_RESOLUTION_INFO = 30
_MAX_RESOLUTION_WEIGHT = 300
_RESOLUTION_WEIGHT_PER_VERTICAL_PIXEL = 0.1
_WEIGHT_FORMAT_LADDER = 60
_WEIGHT_HAS_SIZE_ESTIMATE_BASIS = 20
_WEIGHT_PROTECTED = -1000


@dataclass(frozen=True, slots=True)
class ScoreEvidence:
    kind: str
    summary: str
    weight: int
    safe_detail: str | None = None


@dataclass(frozen=True, slots=True)
class ScoredCandidate:
    group: CandidateGroup
    score: int
    evidence: tuple[ScoreEvidence, ...]


def score_candidate_group(
    group: CandidateGroup,
    protection: ProtectionAssessment,
) -> ScoredCandidate:
    evidence: list[ScoreEvidence] = []

    if protection.blocked:
        evidence.append(
            ScoreEvidence(
                kind="Protection",
                summary=f"blocked: {protection.status}",
                weight=_WEIGHT_PROTECTED,
                safe_detail=protection.reason,
            )
        )
        total = max(_SCORE_MIN, min(_SCORE_MAX, sum(item.weight for item in evidence)))
        return ScoredCandidate(group=group, score=total, evidence=tuple(evidence))

    primary = group.primary
    if primary.engine in _PURPOSE_BUILT_ENGINES:
        evidence.append(
            ScoreEvidence(
                kind="EngineReliability",
                summary=f"{primary.engine} is a purpose-built media extractor",
                weight=_WEIGHT_PURPOSE_BUILT_ENGINE,
                safe_detail=primary.engine,
            )
        )
    else:
        evidence.append(
            ScoreEvidence(
                kind="EngineReliability",
                summary=f"{primary.engine} discovers candidates heuristically",
                weight=_WEIGHT_HEURISTIC_ENGINE,
                safe_detail=primary.engine,
            )
        )

    if len(group.engines) > 1:
        evidence.append(
            ScoreEvidence(
                kind="CrossEngineCorroboration",
                summary=f"independently found by {len(group.engines)} engines",
                weight=_WEIGHT_CROSS_ENGINE_CORROBORATION,
                safe_detail=", ".join(sorted(group.engines)),
            )
        )

    best_codec: str | None = None
    for member in group.members:
        codec = (member.codec or "").casefold()
        if any(codec.startswith(prefix) for prefix in _KNOWN_GOOD_VIDEO_CODEC_PREFIXES):
            best_codec = member.codec
            break
    if best_codec is not None:
        evidence.append(
            ScoreEvidence(
                kind="CodecCompatibility",
                summary="a widely browser-compatible codec is present",
                weight=_WEIGHT_KNOWN_GOOD_CODEC,
                safe_detail=best_codec,
            )
        )

    best_height = max((m.height for m in group.members if m.width and m.height), default=0)
    if best_height > 0:
        resolution_weight = min(
            _MAX_RESOLUTION_WEIGHT,
            round(
                _WEIGHT_HAS_RESOLUTION_INFO + best_height * _RESOLUTION_WEIGHT_PER_VERTICAL_PIXEL
            ),
        )
        evidence.append(
            ScoreEvidence(
                kind="Resolution",
                summary=f"highest observed resolution is {best_height}p",
                weight=resolution_weight,
                safe_detail=f"{best_height}p",
            )
        )

    if len(group.members) > 1:
        evidence.append(
            ScoreEvidence(
                kind="FormatLadder",
                summary=f"a format ladder with {len(group.members)} variants is available",
                weight=_WEIGHT_FORMAT_LADDER,
                safe_detail=str(len(group.members)),
            )
        )

    if any(
        isinstance(m.metadata.get("filesize"), int)
        or isinstance(m.metadata.get("filesize_approx"), int)
        for m in group.members
    ):
        evidence.append(
            ScoreEvidence(
                kind="SizeEstimate",
                summary="an explicit content size is known",
                weight=_WEIGHT_HAS_SIZE_ESTIMATE_BASIS,
                safe_detail=None,
            )
        )

    total = max(_SCORE_MIN, min(_SCORE_MAX, sum(item.weight for item in evidence)))
    return ScoredCandidate(group=group, score=total, evidence=tuple(evidence))
