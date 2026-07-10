from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.security.redaction import redact_headers, redact_url

_MEDIA_MIME_PREFIXES = (
    "video/",
    "audio/",
    "application/x-mpegURL",
    "application/dash+xml",
    "application/vnd.apple.mpegurl",
    "application/vnd.apple.mpegurl.audio",
)

_MEDIA_URL_EXTENSIONS = (".m3u8", ".mpd", ".mp4", ".m4s", ".m4a", ".m4v", ".webm", ".ts")

# Heuristic only: a request/response whose URL contains one of these keywords is
# reported as a possible DRM license exchange (ProtectionStatus.LicenseRequestObserved
# per contracts/enum-registry-v1.json). This is explainable, keyword-based evidence for
# a human/downstream policy to weigh, not a definitive DRM detector - it can both miss
# real license traffic and flag unrelated URLs that happen to contain these words.
_LICENSE_URL_KEYWORDS = ("license", "widevine", "playready", "fairplay", "drm")

_MAX_BODY_SAMPLE_BYTES = 4096


@dataclass
class NetworkMonitor:
    page: Any = field(default=None, repr=False)
    _evidence: list[AnalyzerEvidence] = field(
        default_factory=lambda: list[AnalyzerEvidence](), repr=False
    )
    _listeners: list[tuple[str, Any]] = field(
        default_factory=lambda: list[tuple[str, Any]](), repr=False
    )

    def attach(self, page: Any) -> None:
        self.page = page
        self._add_listener(page, "request", self._on_request)
        self._add_listener(page, "response", self._on_response)
        self._add_listener(page, "framenavigated", self._on_frame_navigated)
        self._add_listener(page, "popup", self._on_popup)
        self._add_listener(page, "download", self._on_download)
        self._add_listener(page, "crash", self._on_crash)

    def _add_listener(self, page: Any, event: str, handler: Any) -> None:
        page.on(event, handler)
        self._listeners.append((event, handler))

    def detach(self) -> None:
        if self.page is not None:
            for event, handler in self._listeners:
                with suppress(Exception):
                    self.page.remove_listener(event, handler)
        self._listeners.clear()
        self.page = None

    def evidence(self) -> list[AnalyzerEvidence]:
        return list(self._evidence)

    def clear(self) -> None:
        self._evidence.clear()

    async def _on_request(self, request: Any) -> None:
        url = request.url
        method = request.method
        resource_type = request.resource_type
        content_type = ""
        with suppress(Exception):
            headers = await request.all_headers()
            content_type = headers.get("content-type", "")

        if self._looks_like_license_request(url):
            self._evidence.append(
                AnalyzerEvidence(
                    engine="browser",
                    kind="protection.signal",
                    safeUrl=redact_url(url),
                    fields={
                        "protectionStatus": "LicenseRequestObserved",
                        "direction": "request",
                        "method": method,
                    },
                )
            )

        if self._is_media_request(url, content_type, resource_type):
            self._evidence.append(
                AnalyzerEvidence(
                    engine="browser",
                    kind="network.request",
                    safeUrl=redact_url(url),
                    fields={
                        "method": method,
                        "resourceType": resource_type,
                        "contentType": content_type,
                    },
                )
            )

    async def _on_response(self, response: Any) -> None:
        url = response.url
        status = response.status
        headers = await response.all_headers()
        content_type = headers.get("content-type", "")

        if self._looks_like_license_request(url):
            self._evidence.append(
                AnalyzerEvidence(
                    engine="browser",
                    kind="protection.signal",
                    safeUrl=redact_url(url),
                    fields={
                        "protectionStatus": "LicenseRequestObserved",
                        "direction": "response",
                        "status": status,
                        "contentType": content_type,
                    },
                )
            )

        if self._is_media_request(url, content_type, ""):
            safe_headers = redact_headers(headers)
            body_sample: str | None = None
            if self._is_text_content(content_type):
                with suppress(Exception):
                    body = await response.body()
                    body_sample = body[:_MAX_BODY_SAMPLE_BYTES].decode("utf-8", errors="replace")

            self._evidence.append(
                AnalyzerEvidence(
                    engine="browser",
                    kind="network.response",
                    safeUrl=redact_url(url),
                    fields={
                        "status": status,
                        "contentType": content_type,
                        "headers": safe_headers,
                        **({"bodySample": body_sample} if body_sample is not None else {}),
                    },
                )
            )

    async def _on_frame_navigated(self, frame: Any) -> None:
        url = frame.url
        is_main = frame == self.page.main_frame if self.page else False
        self._evidence.append(
            AnalyzerEvidence(
                engine="browser",
                kind="frame.navigation",
                safeUrl=redact_url(url),
                fields={"isMainFrame": is_main},
            )
        )

    async def _on_popup(self, popup_page: Any) -> None:
        self._evidence.append(
            AnalyzerEvidence(
                engine="browser",
                kind="page.popup",
                safeUrl=redact_url(popup_page.url),
                fields={},
            )
        )

    async def _on_download(self, download: Any) -> None:
        # accept_downloads=False already makes Chromium refuse the download at the
        # browser level; cancelling here too is defense in depth against a future
        # context-options regression that could otherwise let a file land on disk.
        with suppress(Exception):
            await download.cancel()
        self._evidence.append(
            AnalyzerEvidence(
                engine="browser",
                kind="page.download",
                safeUrl=redact_url(download.url),
                fields={"suggestedFilename": download.suggested_filename, "cancelled": True},
            )
        )

    async def _on_crash(self, _page: Any) -> None:
        self._evidence.append(
            AnalyzerEvidence(
                engine="browser",
                kind="page.crash",
                fields={},
            )
        )

    def _looks_like_license_request(self, url: str) -> bool:
        lower = url.lower()
        return any(keyword in lower for keyword in _LICENSE_URL_KEYWORDS)

    def _is_media_request(self, url: str, content_type: str, resource_type: str) -> bool:
        ct_lower = content_type.lower()
        for prefix in _MEDIA_MIME_PREFIXES:
            if ct_lower.startswith(prefix):
                return True
        if resource_type in ("media", "xhr", "fetch", "document"):
            lower = url.lower()
            for ext in _MEDIA_URL_EXTENSIONS:
                if ext in lower:
                    return True
        return False

    def _is_text_content(self, content_type: str) -> bool:
        ct = content_type.lower()
        return any(
            ct.startswith(p)
            for p in ("application/json", "text/", "application/xml", "application/dash")
        )
