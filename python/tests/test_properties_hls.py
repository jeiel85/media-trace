from __future__ import annotations

import contextlib

import httpx
import m3u8
from hypothesis import given, settings
from hypothesis import strategies as st

from mediatrace_worker.adapters.hls import HlsAdapter
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

MANIFEST_URL = "https://media.example/master.m3u8"

# m3u8.loads() and HlsAdapter._normalize_playlist() are both pure/synchronous (no
# network I/O), so this constructs the adapter once and reuses it - mirrors the
# no-network sync pattern test_hls.py's own test_adapter_id_and_capabilities uses.
_ADAPTER = HlsAdapter(
    client=httpx.AsyncClient(), policy=NetworkTargetPolicy(), limits=WorkerLimits()
)

_HLS_TAG_PREFIXES = (
    "#EXTM3U",
    "#EXT-X-VERSION:",
    "#EXT-X-STREAM-INF:",
    "#EXT-X-KEY:",
    "#EXT-X-MEDIA:",
    "#EXT-X-TARGETDURATION:",
    "#EXT-X-MEDIA-SEQUENCE:",
    "#EXT-X-PLAYLIST-TYPE:",
    "#EXTINF:",
    "#EXT-X-ENDLIST",
    "#EXT-X-BYTERANGE:",
    "#EXT-X-DISCONTINUITY",
)


@st.composite
def _hls_line(draw: st.DrawFn) -> str:
    prefix = draw(st.sampled_from(_HLS_TAG_PREFIXES))
    if prefix.endswith(":"):
        return prefix + draw(st.text(max_size=60))
    return prefix


@st.composite
def _hls_text(draw: st.DrawFn) -> str:
    lines = draw(st.lists(st.one_of(_hls_line(), st.text(max_size=80)), min_size=0, max_size=25))
    return "\n".join(lines)


def _parse_and_normalize(text: str) -> None:
    """Mirrors the exact try/except boundary HlsAdapter.analyze() puts around
    m3u8.loads()+_normalize_playlist(): any Exception raised there is caught and
    converted to engine.failure evidence, so it is an acceptable outcome here too.
    Anything that is *not* an Exception subclass (e.g. a stray BaseException) would
    escape that boundary uncaught in production - which is the bug this test hunts
    for - and is therefore left to propagate and fail the test.
    """
    with contextlib.suppress(Exception):
        playlist = m3u8.loads(text, uri=MANIFEST_URL)
        _ADAPTER._normalize_playlist(playlist, MANIFEST_URL)  # pyright: ignore[reportPrivateUsage]


@given(text=_hls_text())
@settings(max_examples=300)
def test_hls_parsing_is_total_for_structured_garbage(text: str) -> None:
    _parse_and_normalize(text)


@given(text=st.text(max_size=500))
@settings(max_examples=300)
def test_hls_parsing_is_total_for_arbitrary_text(text: str) -> None:
    _parse_and_normalize(text)


@given(
    entries=st.lists(
        st.tuples(
            st.integers(min_value=1_000, max_value=10_000_000),
            st.integers(min_value=64, max_value=7680),
            st.integers(min_value=64, max_value=4320),
        ),
        min_size=1,
        max_size=8,
        unique_by=lambda entry: entry[0],
    )
)
@settings(max_examples=100)
def test_variant_candidate_count_matches_stream_inf_tag_count(
    entries: list[tuple[int, int, int]],
) -> None:
    lines = ["#EXTM3U"]
    for index, (bandwidth, width, height) in enumerate(entries):
        lines.append(f"#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={width}x{height}")
        lines.append(f"variant{index}.m3u8")
    playlist = m3u8.loads("\n".join(lines), uri=MANIFEST_URL)
    evidence = _ADAPTER._normalize_playlist(playlist, MANIFEST_URL)  # pyright: ignore[reportPrivateUsage]
    candidates = [item for item in evidence if item.kind == "candidate"]

    assert len(candidates) == len(entries)
    assert {item.fields["bandwidth"] for item in candidates} == {
        bandwidth for bandwidth, _, _ in entries
    }
    for item in candidates:
        assert item.fields["protected"] is False
