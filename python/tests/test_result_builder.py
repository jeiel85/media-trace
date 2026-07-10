from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import HttpUrl
from referencing import Registry, Resource

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.fingerprint import CandidateGroup
from mediatrace_worker.analyzers.protection_gate import PROTECTION_HLS_KEY_DECLARED, PROTECTION_NONE
from mediatrace_worker.analyzers.result_builder import (
    StageRun,
    analyzer_enum_for,
    build_analysis_result,
)
from mediatrace_worker.analyzers.scoring import ScoredCandidate, ScoreEvidence

_CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"


@pytest.fixture(scope="module")
def analysis_result_validator() -> Draft202012Validator:
    analysis_schema = json.loads((_CONTRACTS_DIR / "analysis-result-v1.schema.json").read_text())
    error_schema = json.loads((_CONTRACTS_DIR / "app-error-v1.schema.json").read_text())
    # referencing.Registry is generic over the schema-document type and jsonschema
    # ships no type stubs at all; both are only reachable here through dict-typed
    # json.loads() output, so pyright cannot resolve either past "Unknown".
    registry = Registry().with_resources(  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType, reportUnknownArgumentType]
        [
            ("app-error-v1.json", Resource.from_contents(error_schema)),
            (analysis_schema["$id"], Resource.from_contents(analysis_schema)),
        ]
    )
    return Draft202012Validator(analysis_schema, registry=registry)  # pyright: ignore[reportUnknownArgumentType]


def _candidate(**overrides: object) -> MediaCandidate:
    defaults: dict[str, object] = {
        "sourceUrl": HttpUrl("https://cdn.example.com/720p.mp4"),
        "mediaType": "mp4",
        "engine": "yt-dlp",
        "formatId": "137",
        "width": 1280,
        "height": 720,
        "codec": "avc1.640028",
        "bandwidth": 2500,
        "metadata": {"title": "Fixture video", "duration": 42, "filesize": 1000},
    }
    defaults.update(overrides)
    return MediaCandidate(**defaults)  # type: ignore[arg-type]


def _group(*members: MediaCandidate) -> CandidateGroup:
    return CandidateGroup(members=members, merge_rule="test")


def _scored(group: CandidateGroup, score: int = 250) -> ScoredCandidate:
    return ScoredCandidate(
        group=group,
        score=score,
        evidence=(ScoreEvidence(kind="EngineReliability", summary="yt-dlp", weight=150),),
    )


class TestSchemaConformance:
    def test_unprotected_result_validates_against_schema(
        self, analysis_result_validator: Draft202012Validator
    ) -> None:
        group = _group(_candidate())
        result = build_analysis_result(
            analysis_job_id=str(uuid.uuid4()),
            page_url="https://example.test/watch?id=abc&token=secret123",
            secret_lease_id=None,
            state="Completed",
            scored_candidates=[(_scored(group), PROTECTION_NONE)],
            stage_runs=[
                StageRun(
                    analyzer="YtDlp",
                    outcome="SucceededWithCandidates",
                    started_at_utc=datetime.now(UTC),
                    elapsed_ms=120,
                )
            ],
            tool_versions={"yt-dlp": "2026.6.9"},
            configuration_fingerprint="a" * 64,
            created_at_utc=datetime.now(UTC),
            completed_at_utc=datetime.now(UTC),
        )
        analysis_result_validator.validate(result)  # pyright: ignore[reportUnknownMemberType]
        assert result["recommendedCandidateId"] == result["candidates"][0]["id"]

    def test_protected_result_validates_and_is_not_recommended(
        self, analysis_result_validator: Draft202012Validator
    ) -> None:
        group = _group(_candidate(engine="hls", protected=True))
        result = build_analysis_result(
            analysis_job_id=str(uuid.uuid4()),
            page_url="https://example.test/live",
            secret_lease_id=None,
            state="ProtectedMediaDetected",
            scored_candidates=[(_scored(group, score=-1000), PROTECTION_HLS_KEY_DECLARED)],
            stage_runs=[],
            tool_versions={},
            configuration_fingerprint="b" * 64,
            created_at_utc=datetime.now(UTC),
            completed_at_utc=datetime.now(UTC),
        )
        analysis_result_validator.validate(result)  # pyright: ignore[reportUnknownMemberType]
        assert result["recommendedCandidateId"] is None
        assert result["protectionStatus"] == PROTECTION_HLS_KEY_DECLARED

    def test_failed_result_with_error_validates(
        self, analysis_result_validator: Draft202012Validator
    ) -> None:
        result = build_analysis_result(
            analysis_job_id=str(uuid.uuid4()),
            page_url="https://example.test/broken",
            secret_lease_id=None,
            state="Failed",
            scored_candidates=[],
            stage_runs=[
                StageRun(
                    analyzer="YtDlp",
                    outcome="FatalFailure",
                    started_at_utc=datetime.now(UTC),
                    elapsed_ms=5,
                    error_code="WRK-500",
                )
            ],
            tool_versions={},
            configuration_fingerprint="c" * 64,
            created_at_utc=datetime.now(UTC),
            completed_at_utc=datetime.now(UTC),
            error={
                "contractVersion": 1,
                "code": "WRK-500",
                "severity": "Error",
                "userMessageKey": "analysis.failed",
                "safeTechnicalMessage": "worker crashed",
                "isRetryable": True,
                "recommendedAction": "Retry",
                "safeContext": {},
            },
        )
        analysis_result_validator.validate(result)  # pyright: ignore[reportUnknownMemberType]
        assert result["candidates"] == []
        assert result["recommendedCandidateId"] is None

    def test_no_candidates_validates(self, analysis_result_validator: Draft202012Validator) -> None:
        result = build_analysis_result(
            analysis_job_id=str(uuid.uuid4()),
            page_url="https://example.test/empty",
            secret_lease_id=None,
            state="Completed",
            scored_candidates=[],
            stage_runs=[],
            tool_versions={},
            configuration_fingerprint="d" * 64,
            created_at_utc=datetime.now(UTC),
            completed_at_utc=datetime.now(UTC),
        )
        analysis_result_validator.validate(result)  # pyright: ignore[reportUnknownMemberType]


class TestRedaction:
    def test_source_page_url_query_is_redacted(self) -> None:
        result = build_analysis_result(
            analysis_job_id=str(uuid.uuid4()),
            page_url="https://example.test/watch?token=SECRET_TOKEN_VALUE",
            secret_lease_id=None,
            state="Completed",
            scored_candidates=[],
            stage_runs=[],
            tool_versions={},
            configuration_fingerprint="e" * 64,
            created_at_utc=datetime.now(UTC),
            completed_at_utc=None,
        )
        assert "SECRET_TOKEN_VALUE" not in result["sourcePage"]["displayUrl"]

    def test_candidate_url_is_redacted(self) -> None:
        group = _group(
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/video.mp4?sig=SECRET_SIG_VALUE"))
        )
        result = build_analysis_result(
            analysis_job_id=str(uuid.uuid4()),
            page_url="https://example.test/watch",
            secret_lease_id=None,
            state="Completed",
            scored_candidates=[(_scored(group), PROTECTION_NONE)],
            stage_runs=[],
            tool_versions={},
            configuration_fingerprint="f" * 64,
            created_at_utc=datetime.now(UTC),
            completed_at_utc=None,
        )
        serialized = json.dumps(result)
        assert "SECRET_SIG_VALUE" not in serialized


class TestAnalyzerEnumMapping:
    @pytest.mark.parametrize(
        ("adapter_id", "expected"),
        [
            ("yt-dlp", "YtDlp"),
            ("streamlink", "Streamlink"),
            ("static-html", "Static"),
            ("browser", "Browser"),
            ("hls", "Manifest"),
            ("dash", "Manifest"),
            ("some-future-adapter", "SiteAdapter"),
        ],
    )
    def test_mapping(self, adapter_id: str, expected: str) -> None:
        assert analyzer_enum_for(adapter_id) == expected
