from __future__ import annotations

from importlib.util import find_spec

_CAPABILITY_MODULES: tuple[tuple[str, str], ...] = (
    ("extract.yt_dlp", "yt_dlp"),
    ("extract.streamlink", "streamlink"),
    ("browser.chromium", "playwright"),
    ("analyze.static_html", "selectolax"),
    ("analyze.hls", "m3u8"),
    ("analyze.dash", "lxml"),
    ("analyze.site_rule", "jmespath"),
    ("download.httpx", "httpx"),
)


def detect_python_capabilities() -> tuple[str, ...]:
    return tuple(
        capability
        for capability, module_name in _CAPABILITY_MODULES
        if find_spec(module_name) is not None
    )
