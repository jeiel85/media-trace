from __future__ import annotations

from pydantic import HttpUrl

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.fingerprint import build_candidate_groups


def _candidate(**overrides: object) -> MediaCandidate:
    defaults: dict[str, object] = {
        "sourceUrl": HttpUrl("https://cdn.example.com/a.mp4"),
        "mediaType": "mp4",
        "engine": "yt-dlp",
    }
    defaults.update(overrides)
    return MediaCandidate(**defaults)  # type: ignore[arg-type]


class TestSameSourceVariantGrouping:
    def test_hls_variants_sharing_manifest_url_are_one_group(self) -> None:
        manifest = HttpUrl("https://cdn.example.com/master.m3u8")
        candidates = [
            _candidate(
                sourceUrl=HttpUrl("https://cdn.example.com/720p.m3u8"),
                manifestUrl=manifest,
                engine="hls",
            ),
            _candidate(
                sourceUrl=HttpUrl("https://cdn.example.com/1080p.m3u8"),
                manifestUrl=manifest,
                engine="hls",
            ),
        ]
        groups = build_candidate_groups(candidates)
        assert len(groups) == 1
        assert len(groups[0].members) == 2

    def test_ytdlp_format_ladder_from_one_extraction_is_one_group(self) -> None:
        candidates = [
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/137.mp4"), formatId="137"),
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/18.mp4"), formatId="18"),
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/22.mp4"), formatId="22"),
        ]
        groups = build_candidate_groups(candidates)
        assert len(groups) == 1
        assert len(groups[0].members) == 3
        assert groups[0].engines == {"yt-dlp"}

    def test_distinct_direct_urls_from_same_engine_are_separate_groups(self) -> None:
        candidates = [
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/a.mp4"), engine="streamlink"),
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/b.mp4"), engine="streamlink"),
        ]
        groups = build_candidate_groups(candidates)
        assert len(groups) == 2


class TestCrossEngineDedup:
    def test_identical_source_url_from_two_engines_merges(self) -> None:
        shared_url = HttpUrl("https://cdn.example.com/live.m3u8")
        candidates = [
            _candidate(sourceUrl=shared_url, engine="streamlink"),
            _candidate(sourceUrl=shared_url, engine="hls"),
        ]
        groups = build_candidate_groups(candidates)
        assert len(groups) == 1
        assert groups[0].engines == {"streamlink", "hls"}
        assert groups[0].merge_rule == "cross-engine sourceUrl match"

    def test_url_query_and_case_normalized_for_matching(self) -> None:
        candidates = [
            _candidate(sourceUrl=HttpUrl("HTTPS://CDN.example.com/a.mp4?x=1"), engine="streamlink"),
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/a.mp4?x=1"), engine="hls"),
        ]
        groups = build_candidate_groups(candidates)
        assert len(groups) == 1

    def test_same_engine_never_merges_via_cross_engine_pass(self) -> None:
        # Two separately-bucketed direct URLs from the SAME engine must stay separate
        # even if (hypothetically) their identity keys coincided - the cross-engine
        # pass only merges across *different* engines.
        candidates = [
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/a.mp4"), engine="streamlink"),
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/b.mp4"), engine="streamlink"),
        ]
        groups = build_candidate_groups(candidates)
        assert len(groups) == 2

    def test_no_merge_when_no_shared_url(self) -> None:
        candidates = [
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/a.mp4"), engine="streamlink"),
            _candidate(sourceUrl=HttpUrl("https://cdn.example.com/b.mp4"), engine="hls"),
        ]
        groups = build_candidate_groups(candidates)
        assert len(groups) == 2


class TestGroupProperties:
    def test_empty_input_returns_empty(self) -> None:
        assert build_candidate_groups([]) == []

    def test_primary_returns_first_member(self) -> None:
        c1 = _candidate(sourceUrl=HttpUrl("https://cdn.example.com/a.mp4"))
        groups = build_candidate_groups([c1])
        assert groups[0].primary == c1

    def test_all_members_preserved_after_merge(self) -> None:
        shared_url = HttpUrl("https://cdn.example.com/live.m3u8")
        a = _candidate(sourceUrl=shared_url, engine="streamlink")
        b = _candidate(sourceUrl=shared_url, engine="hls")
        groups = build_candidate_groups([a, b])
        assert len(groups[0].members) == 2
        assert a in groups[0].members
        assert b in groups[0].members
