from __future__ import annotations

from pydantic import HttpUrl

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.analyzers.fingerprint import CandidateGroup
from mediatrace_worker.analyzers.protection_gate import (
    PROTECTION_DASH_CONTENT_PROTECTION,
    PROTECTION_EME_API_OBSERVED,
    PROTECTION_ENCRYPTED_MEDIA_EVENT_OBSERVED,
    PROTECTION_HLS_KEY_DECLARED,
    PROTECTION_LICENSE_REQUEST_OBSERVED,
    PROTECTION_NONE,
    PROTECTION_SUSPECTED_ENCRYPTED,
    assess_protection,
)


def _candidate(**overrides: object) -> MediaCandidate:
    defaults: dict[str, object] = {
        "sourceUrl": HttpUrl("https://cdn.example.com/a.mp4"),
        "mediaType": "mp4",
        "engine": "yt-dlp",
    }
    defaults.update(overrides)
    return MediaCandidate(**defaults)  # type: ignore[arg-type]


def _group(*candidates: MediaCandidate) -> CandidateGroup:
    return CandidateGroup(members=tuple(candidates), merge_rule="test")


def _browser_signal(protection_status: str) -> AnalyzerEvidence:
    return AnalyzerEvidence(
        engine="browser", kind="protection.signal", fields={"protectionStatus": protection_status}
    )


class TestPerCandidateSignals:
    def test_unprotected_candidate_is_none(self) -> None:
        group = _group(_candidate(protected=False))
        result = assess_protection(group, [])
        assert result.status == PROTECTION_NONE
        assert result.blocked is False
        assert result.reason is None

    def test_hls_protected_candidate(self) -> None:
        group = _group(_candidate(engine="hls", protected=True))
        result = assess_protection(group, [])
        assert result.status == PROTECTION_HLS_KEY_DECLARED
        assert result.blocked is True

    def test_dash_protected_candidate(self) -> None:
        group = _group(_candidate(engine="dash", protected=True))
        result = assess_protection(group, [])
        assert result.status == PROTECTION_DASH_CONTENT_PROTECTION
        assert result.blocked is True

    def test_ytdlp_protected_falls_back_to_suspected(self) -> None:
        group = _group(_candidate(engine="yt-dlp", protected=True))
        result = assess_protection(group, [])
        assert result.status == PROTECTION_SUSPECTED_ENCRYPTED
        assert result.blocked is True

    def test_hls_signal_takes_priority_over_other_member_protected(self) -> None:
        group = _group(
            _candidate(engine="yt-dlp", protected=True),
            _candidate(
                engine="hls", protected=True, sourceUrl=HttpUrl("https://cdn.example.com/b.mp4")
            ),
        )
        result = assess_protection(group, [])
        assert result.status == PROTECTION_HLS_KEY_DECLARED


class TestBrowserPageWideSignals:
    def test_license_request_observed_blocks_group(self) -> None:
        group = _group(_candidate(protected=False))
        page_evidence = [_browser_signal(PROTECTION_LICENSE_REQUEST_OBSERVED)]
        result = assess_protection(group, page_evidence)
        assert result.status == PROTECTION_LICENSE_REQUEST_OBSERVED
        assert result.blocked is True

    def test_encrypted_media_event_observed(self) -> None:
        group = _group(_candidate(protected=False))
        page_evidence = [_browser_signal(PROTECTION_ENCRYPTED_MEDIA_EVENT_OBSERVED)]
        result = assess_protection(group, page_evidence)
        assert result.status == PROTECTION_ENCRYPTED_MEDIA_EVENT_OBSERVED

    def test_eme_api_observed_is_weakest_browser_signal(self) -> None:
        group = _group(_candidate(protected=False))
        page_evidence = [_browser_signal(PROTECTION_EME_API_OBSERVED)]
        result = assess_protection(group, page_evidence)
        assert result.status == PROTECTION_EME_API_OBSERVED

    def test_license_request_outranks_eme_api_when_both_present(self) -> None:
        group = _group(_candidate(protected=False))
        page_evidence = [
            _browser_signal(PROTECTION_EME_API_OBSERVED),
            _browser_signal(PROTECTION_LICENSE_REQUEST_OBSERVED),
        ]
        result = assess_protection(group, page_evidence)
        assert result.status == PROTECTION_LICENSE_REQUEST_OBSERVED

    def test_hls_signal_outranks_browser_page_wide_signal(self) -> None:
        group = _group(_candidate(engine="hls", protected=True))
        page_evidence = [_browser_signal(PROTECTION_EME_API_OBSERVED)]
        result = assess_protection(group, page_evidence)
        assert result.status == PROTECTION_HLS_KEY_DECLARED

    def test_non_browser_engine_protection_signal_is_ignored(self) -> None:
        group = _group(_candidate(protected=False))
        page_evidence = [
            AnalyzerEvidence(
                engine="hls",
                kind="protection.signal",
                fields={"method": "AES-128"},
            )
        ]
        result = assess_protection(group, page_evidence)
        assert result.status == PROTECTION_NONE

    def test_non_protection_signal_kind_is_ignored(self) -> None:
        group = _group(_candidate(protected=False))
        page_evidence = [
            AnalyzerEvidence(engine="browser", kind="media.playing", fields={}),
        ]
        result = assess_protection(group, page_evidence)
        assert result.status == PROTECTION_NONE
