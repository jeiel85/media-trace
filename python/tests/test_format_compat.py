from __future__ import annotations

from pydantic import HttpUrl

from mediatrace_worker.adapters.base import MediaCandidate
from mediatrace_worker.analyzers.format_compat import (
    FormatCompatibility,
    assess_compatibility,
    estimate_size_bytes,
)


def _candidate(
    *,
    mediaType: str = "unknown",
    codec: str | None = None,
    bandwidth: int | None = None,
    protected: bool = False,
    metadata: dict[str, object] | None = None,
) -> MediaCandidate:
    return MediaCandidate(
        sourceUrl=HttpUrl("https://example.com/video"),
        mediaType=mediaType,
        engine="yt-dlp",
        codec=codec,
        bandwidth=bandwidth,
        protected=protected,
        metadata=metadata or {},
    )


class TestEstimateSizeBytes:
    def test_filesize_takes_precedence_over_bandwidth(self) -> None:
        candidate = _candidate(
            bandwidth=8_000_000,
            metadata={"filesize": 12_345, "filesize_approx": 99_999},
        )
        assert estimate_size_bytes(candidate, duration_seconds=60.0) == 12_345

    def test_filesize_approx_used_when_filesize_absent(self) -> None:
        candidate = _candidate(
            bandwidth=8_000_000,
            metadata={"filesize_approx": 54_321},
        )
        assert estimate_size_bytes(candidate, duration_seconds=60.0) == 54_321

    def test_bandwidth_and_duration_produce_plausible_estimate(self) -> None:
        # bandwidth is assumed bits/second (HLS/DASH BANDWIDTH convention): a 2 Mbit/s
        # stream over 100 seconds is 2_000_000 * 100 / 8 = 25_000_000 bytes (~25 MB).
        candidate = _candidate(bandwidth=2_000_000, metadata={})
        estimate = estimate_size_bytes(candidate, duration_seconds=100.0)
        assert estimate == 25_000_000

    def test_no_filesize_no_bandwidth_returns_none(self) -> None:
        candidate = _candidate(metadata={})
        assert estimate_size_bytes(candidate, duration_seconds=60.0) is None

    def test_bandwidth_without_duration_returns_none(self) -> None:
        candidate = _candidate(bandwidth=2_000_000, metadata={})
        assert estimate_size_bytes(candidate) is None

    def test_bandwidth_with_zero_duration_returns_none(self) -> None:
        candidate = _candidate(bandwidth=2_000_000, metadata={})
        assert estimate_size_bytes(candidate, duration_seconds=0.0) is None

    def test_non_numeric_filesize_is_ignored(self) -> None:
        candidate = _candidate(
            bandwidth=8_000_000,
            metadata={"filesize": "unknown"},
        )
        assert estimate_size_bytes(candidate, duration_seconds=10.0) is not None

    def test_bool_filesize_is_not_misread_as_size(self) -> None:
        candidate = _candidate(metadata={"filesize": True})
        assert estimate_size_bytes(candidate) is None


class TestAssessCompatibility:
    def test_h264_mp4_is_playable_no_remux(self) -> None:
        candidate = _candidate(
            mediaType="137 - 1080p",
            codec="avc1.640028",
            metadata={"ext": "mp4"},
        )
        result = assess_compatibility(candidate)
        assert isinstance(result, FormatCompatibility)
        assert result.playableInBrowser is True
        assert result.requiresRemux is False
        assert result.containerKnown is True

    def test_h264_via_mediatype_mp4(self) -> None:
        candidate = _candidate(mediaType="mp4", codec="H264", metadata={})
        result = assess_compatibility(candidate)
        assert result.playableInBrowser is True
        assert result.containerKnown is True

    def test_vp9_webm_is_playable(self) -> None:
        candidate = _candidate(mediaType="unknown", codec="vp09.00.10.08", metadata={"ext": "webm"})
        result = assess_compatibility(candidate)
        assert result.playableInBrowser is True
        assert result.containerKnown is True

    def test_av1_webm_is_playable(self) -> None:
        candidate = _candidate(mediaType="webm", codec="av01.0.05M.08", metadata={})
        result = assess_compatibility(candidate)
        assert result.playableInBrowser is True

    def test_hls_is_playable(self) -> None:
        candidate = _candidate(mediaType="hls", codec=None, metadata={})
        result = assess_compatibility(candidate)
        assert result.playableInBrowser is True
        assert result.requiresRemux is False
        assert result.containerKnown is True

    def test_dash_is_not_playable_mentions_mse(self) -> None:
        candidate = _candidate(mediaType="dash", codec="avc1.640028", metadata={"ext": "mp4"})
        result = assess_compatibility(candidate)
        assert result.playableInBrowser is False
        assert result.containerKnown is True
        assert "MSE" in result.reason or "Media Source" in result.reason

    def test_protected_short_circuits_even_with_compatible_codec(self) -> None:
        candidate = _candidate(
            mediaType="mp4",
            codec="avc1.640028",
            metadata={"ext": "mp4"},
            protected=True,
        )
        result = assess_compatibility(candidate)
        assert result.playableInBrowser is False
        assert "protect" in result.reason.lower() or "drm" in result.reason.lower()

    def test_unknown_codec_container_not_confidently_requires_remux(self) -> None:
        candidate = _candidate(mediaType="unknown", codec="totally-made-up-codec", metadata={})
        result = assess_compatibility(candidate)
        assert result.containerKnown is False
        assert result.requiresRemux is False
        assert result.playableInBrowser is False

    def test_missing_codec_and_mediatype_metadata_do_not_crash(self) -> None:
        candidate = _candidate(mediaType="unknown", codec=None, metadata={})
        result = assess_compatibility(candidate)
        assert isinstance(result, FormatCompatibility)
        assert result.containerKnown is False

    def test_none_ext_metadata_value_does_not_crash(self) -> None:
        candidate = _candidate(mediaType="unknown", codec="avc1.640028", metadata={"ext": None})
        result = assess_compatibility(candidate)
        assert isinstance(result, FormatCompatibility)
