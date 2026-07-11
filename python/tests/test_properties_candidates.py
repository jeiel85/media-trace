from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import HttpUrl

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.fingerprint import build_candidate_groups

_HOSTS = ("cdn.example.com", "media.example.org", "assets.example.net")
_PATH_SEGMENT = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=10)
_ENGINES = ("yt-dlp", "hls", "dash", "streamlink", "browser")


@st.composite
def _url(draw: st.DrawFn) -> HttpUrl:
    host = draw(st.sampled_from(_HOSTS))
    segments = draw(st.lists(_PATH_SEGMENT, min_size=1, max_size=4))
    query = draw(st.integers(min_value=0, max_value=999999))
    return HttpUrl(f"https://{host}/" + "/".join(segments) + f"?q={query}")


@st.composite
def _candidate(draw: st.DrawFn) -> MediaCandidate:
    return MediaCandidate(
        sourceUrl=draw(_url()),
        mediaType=draw(st.sampled_from(("mp4", "hls", "dash"))),
        engine=draw(st.sampled_from(_ENGINES)),
    )


@given(candidates=st.lists(_candidate(), min_size=0, max_size=20))
@settings(max_examples=150)
def test_build_candidate_groups_never_loses_a_candidate(
    candidates: list[MediaCandidate],
) -> None:
    groups = build_candidate_groups(candidates)
    input_ids = {id(candidate) for candidate in candidates}
    output_ids = [id(member) for group in groups for member in group.members]
    # Every input object reference shows up exactly once across all groups: no
    # candidate is dropped, and none is duplicated into more than one group.
    assert len(output_ids) == len(candidates)
    assert set(output_ids) == input_ids


@given(
    shared_url=_url(),
    engine_a=st.sampled_from(_ENGINES),
    engine_b=st.sampled_from(_ENGINES),
    other_candidates=st.lists(_candidate(), min_size=0, max_size=10),
)
@settings(max_examples=150)
def test_shared_source_url_across_different_engines_always_merges(
    shared_url: HttpUrl,
    engine_a: str,
    engine_b: str,
    other_candidates: list[MediaCandidate],
) -> None:
    if engine_a == engine_b:
        return
    a = MediaCandidate(sourceUrl=shared_url, mediaType="mp4", engine=engine_a)
    b = MediaCandidate(sourceUrl=shared_url, mediaType="mp4", engine=engine_b)
    groups = build_candidate_groups([a, b, *other_candidates])
    owning_group = next(g for g in groups if a in g.members)
    assert b in owning_group.members


@given(
    manifest_url=_url(),
    variant_a=_url(),
    variant_b=_url(),
    engine=st.sampled_from(_ENGINES),
    other_candidates=st.lists(_candidate(), min_size=0, max_size=10),
)
@settings(max_examples=150)
def test_shared_manifest_url_variants_always_merge(
    manifest_url: HttpUrl,
    variant_a: HttpUrl,
    variant_b: HttpUrl,
    engine: str,
    other_candidates: list[MediaCandidate],
) -> None:
    a = MediaCandidate(
        sourceUrl=variant_a, manifestUrl=manifest_url, mediaType="hls", engine=engine
    )
    b = MediaCandidate(
        sourceUrl=variant_b, manifestUrl=manifest_url, mediaType="hls", engine=engine
    )
    groups = build_candidate_groups([a, b, *other_candidates])
    owning_group = next(g for g in groups if a in g.members)
    assert b in owning_group.members
