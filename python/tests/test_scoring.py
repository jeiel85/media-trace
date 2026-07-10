from __future__ import annotations

from pydantic import HttpUrl

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.fingerprint import CandidateGroup
from mediatrace_worker.analyzers.protection_gate import ProtectionAssessment
from mediatrace_worker.analyzers.scoring import score_candidate_group

_UNBLOCKED = ProtectionAssessment(status="None", blocked=False, reason=None)
_BLOCKED = ProtectionAssessment(status="HlsKeyDeclared", blocked=True, reason="key declared")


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


class TestBlockedCandidates:
    def test_blocked_candidate_scores_at_minimum(self) -> None:
        result = score_candidate_group(_group(_candidate()), _BLOCKED)
        assert result.score == -1000
        assert any(e.kind == "Protection" for e in result.evidence)

    def test_blocked_candidate_skips_other_scoring_factors(self) -> None:
        result = score_candidate_group(
            _group(_candidate(codec="avc1.640028", width=1920, height=1080)), _BLOCKED
        )
        assert len(result.evidence) == 1
        assert result.evidence[0].kind == "Protection"


class TestEngineReliability:
    def test_purpose_built_engine_scores_higher_than_heuristic(self) -> None:
        purpose_built = score_candidate_group(_group(_candidate(engine="yt-dlp")), _UNBLOCKED)
        heuristic = score_candidate_group(_group(_candidate(engine="static-html")), _UNBLOCKED)
        assert purpose_built.score > heuristic.score


class TestCrossEngineCorroboration:
    def test_multi_engine_group_scores_higher(self) -> None:
        shared = HttpUrl("https://cdn.example.com/live.m3u8")
        single = score_candidate_group(
            _group(_candidate(engine="hls", sourceUrl=shared)), _UNBLOCKED
        )
        multi = score_candidate_group(
            _group(
                _candidate(engine="hls", sourceUrl=shared),
                _candidate(engine="streamlink", sourceUrl=shared),
            ),
            _UNBLOCKED,
        )
        assert multi.score > single.score
        assert any(e.kind == "CrossEngineCorroboration" for e in multi.evidence)
        assert not any(e.kind == "CrossEngineCorroboration" for e in single.evidence)


class TestCodecAndResolution:
    def test_known_good_codec_scores_higher_than_unknown(self) -> None:
        known = score_candidate_group(_group(_candidate(codec="avc1.640028")), _UNBLOCKED)
        unknown = score_candidate_group(_group(_candidate(codec="mystery-codec")), _UNBLOCKED)
        assert known.score > unknown.score

    def test_higher_resolution_scores_higher(self) -> None:
        hd = score_candidate_group(_group(_candidate(width=1920, height=1080)), _UNBLOCKED)
        sd = score_candidate_group(_group(_candidate(width=640, height=360)), _UNBLOCKED)
        assert hd.score > sd.score

    def test_no_resolution_info_omits_resolution_evidence(self) -> None:
        result = score_candidate_group(_group(_candidate()), _UNBLOCKED)
        assert not any(e.kind == "Resolution" for e in result.evidence)


class TestFormatLadderAndSize:
    def test_format_ladder_bonus_for_multiple_members(self) -> None:
        single = score_candidate_group(_group(_candidate()), _UNBLOCKED)
        ladder = score_candidate_group(
            _group(
                _candidate(sourceUrl=HttpUrl("https://cdn.example.com/a.mp4"), formatId="1"),
                _candidate(sourceUrl=HttpUrl("https://cdn.example.com/b.mp4"), formatId="2"),
            ),
            _UNBLOCKED,
        )
        assert ladder.score > single.score
        assert any(e.kind == "FormatLadder" for e in ladder.evidence)

    def test_explicit_filesize_scores_higher(self) -> None:
        with_size = score_candidate_group(
            _group(_candidate(metadata={"filesize": 12345})), _UNBLOCKED
        )
        without_size = score_candidate_group(_group(_candidate()), _UNBLOCKED)
        assert with_size.score > without_size.score


class TestScoreBounds:
    def test_score_never_exceeds_max(self) -> None:
        members = tuple(
            _candidate(
                sourceUrl=HttpUrl(f"https://cdn.example.com/{i}.mp4"),
                engine="yt-dlp",
                codec="avc1.640028",
                width=3840,
                height=2160,
                metadata={"filesize": 1},
            )
            for i in range(10)
        )
        group = CandidateGroup(members=members, merge_rule="test")
        result = score_candidate_group(group, _UNBLOCKED)
        assert result.score <= 1000
