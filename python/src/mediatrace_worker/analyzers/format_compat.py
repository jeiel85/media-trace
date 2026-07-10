"""Format compatibility and download-size estimation heuristics.

This module is pure logic: no I/O, no network, no filesystem access, and it does not
subclass ``BaseAnalyzerAdapter``. It operates on already-produced
``mediatrace_worker.adapters.base.MediaCandidate`` objects, i.e. it runs *after*
candidates exist (produced by yt-dlp/streamlink/HLS/DASH/static-html analyzers), to give
GOAL 8's UI and GOAL 9's download planning a reasonable v1 estimate of "how big is this
download" and "will this play natively in a browser".

The heuristics below are intentionally modest. They cover the common, clearly-correct
cases (H.264 in an MP4-family container, VP9/AV1 in WebM, HLS, DASH) rather than
attempting an exhaustive codec/container compatibility matrix. Anything outside those
cases is honestly reported as "unknown" rather than guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mediatrace_worker.adapters.base import MediaCandidate


def _numeric_metadata_value(metadata: dict[str, Any], key: str) -> int | None:
    """Read a positive numeric size out of a candidate's metadata dict, or None.

    ``bool`` is a subclass of ``int`` in Python, so it is explicitly excluded here -
    otherwise a stray ``True``/``False`` value under this key would be silently
    misread as a byte count (1/0).
    """
    value = metadata.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value <= 0:
        return None
    return int(value)


def estimate_size_bytes(
    candidate: MediaCandidate,
    *,
    duration_seconds: float | None = None,
) -> int | None:
    """Best-effort estimated download size in bytes, or None if there is no basis.

    Precedence, from most to least authoritative:

    1. ``metadata["filesize"]`` - an exact size already reported by the source engine.
    2. ``metadata["filesize_approx"]`` - an approximate size reported by the source
       engine.
    3. ``candidate.bandwidth * duration_seconds`` - derived from stream bitrate, only
       when both a bandwidth and a positive duration are available.
    4. Otherwise, None: there is nothing to base an estimate on.

    KNOWN LIMITATION - cross-engine unit mismatch in ``candidate.bandwidth``:
    this function assumes ``candidate.bandwidth`` is in bits/second, matching the
    HLS/DASH adapters' native ``#EXT-X-STREAM-INF:BANDWIDTH`` / MPD ``@bandwidth``
    convention (bits/second per the HLS and DASH specs). The yt-dlp adapter
    (adapters/ytdlp.py), however, populates ``bandwidth`` directly from yt-dlp's own
    ``tbr``/``abr`` fields, which yt-dlp's own docs define as kbps (1000 bits/sec) -
    NOT bits/second. A bandwidth-derived estimate computed here for a yt-dlp candidate
    would therefore come out roughly 1000x too small. This is a genuine pre-existing
    inconsistency between adapters' unit conventions, not something this module can fix
    (adapters/ytdlp.py is out of scope for this change); reconciling adapter-side units
    is left to a future GOAL. In practice yt-dlp candidates carry an explicit
    ``filesize``/``filesize_approx`` whenever the size is known, which takes precedence
    over the bandwidth estimate and sidesteps the mismatch for those candidates.
    """
    filesize = _numeric_metadata_value(candidate.metadata, "filesize")
    if filesize is not None:
        return filesize

    filesize_approx = _numeric_metadata_value(candidate.metadata, "filesize_approx")
    if filesize_approx is not None:
        return filesize_approx

    if (
        candidate.bandwidth is not None
        and candidate.bandwidth > 0
        and duration_seconds is not None
        and duration_seconds > 0
    ):
        # bandwidth is assumed bits/second (see the unit-mismatch note above);
        # bytes = bits/sec * sec / 8 bits-per-byte.
        return int(candidate.bandwidth * duration_seconds / 8)

    return None


@dataclass(frozen=True, slots=True)
class FormatCompatibility:
    """A short, explainable assessment of whether a candidate plays in a browser."""

    playableInBrowser: bool
    requiresRemux: bool
    containerKnown: bool
    reason: str


def assess_compatibility(candidate: MediaCandidate) -> FormatCompatibility:
    """Assess browser-playability of a candidate using modest codec/container rules.

    ``codec``/``mediaType``/metadata values are all treated defensively (missing or
    unexpected types never raise) since they originate from third-party engine output
    normalized upstream.
    """
    # Protection (DRM/encryption) makes any codec/container analysis moot: browsers
    # cannot play protected media without a licensed CDM/EME flow this product does not
    # implement. Short-circuit before any codec heuristics run.
    if candidate.protected:
        return FormatCompatibility(
            playableInBrowser=False,
            requiresRemux=False,
            containerKnown=False,
            reason="candidate is protected/DRM-restricted; browser playback is blocked "
            "regardless of codec or container",
        )

    media_type = candidate.mediaType.strip().lower()
    codec = (candidate.codec or "").strip().lower()
    ext_value = candidate.metadata.get("ext")
    ext = ext_value.strip().lower() if isinstance(ext_value, str) else ""

    # HLS is treated as playable at the product level: modern browsers either play it
    # natively (Safari) or via an hls.js-style MSE shim, which this product assumes is
    # available wherever HLS playback is offered.
    if media_type == "hls":
        return FormatCompatibility(
            playableInBrowser=True,
            requiresRemux=False,
            containerKnown=True,
            reason="HLS is playable via native Safari support or an hls.js-style MSE player",
        )

    # DASH has no native <video src> playback path in any browser; it always needs a
    # Media Source Extensions (MSE) player to demux/feed segments.
    if media_type == "dash":
        return FormatCompatibility(
            playableInBrowser=False,
            requiresRemux=False,
            containerKnown=True,
            reason="DASH requires a Media Source Extensions (MSE) player; there is no "
            "native <video src> playback path",
        )

    # H.264/AVC in an MP4-family container is the single most broadly browser-supported
    # combination in existence; safe to call this a clearly-correct case.
    is_h264 = codec.startswith("avc1") or "h264" in codec
    is_mp4_family = ext in {"mp4", "m4a"} or "mp4" in media_type
    if is_h264 and is_mp4_family:
        return FormatCompatibility(
            playableInBrowser=True,
            requiresRemux=False,
            containerKnown=True,
            reason="H.264/AVC in an MP4-family container is broadly supported by browsers",
        )

    # VP9/AV1 in WebM has broad support across current Chromium/Firefox releases.
    is_vp9_or_av1 = codec.startswith(("vp9", "vp09", "av01"))
    is_webm = ext == "webm" or "webm" in media_type
    if is_vp9_or_av1 and is_webm:
        return FormatCompatibility(
            playableInBrowser=True,
            requiresRemux=False,
            containerKnown=True,
            reason="VP9/AV1 in WebM has broad support in modern browsers",
        )

    # Anything else is genuinely unrecognized by this v1 heuristic set. Do not claim
    # requiresRemux=True here - that would assert a fact ("remuxing fixes this") we have
    # no basis for; it is simply unknown.
    return FormatCompatibility(
        playableInBrowser=False,
        requiresRemux=False,
        containerKnown=False,
        reason="unrecognized codec/container, compatibility unknown",
    )
