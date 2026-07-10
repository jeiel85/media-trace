from __future__ import annotations

from typing import Any

import pytest
from playwright.async_api import Page, Route

from mediatrace_worker.browser.manager import BrowserManager
from mediatrace_worker.browser.media import MediaDetector

pytestmark = [pytest.mark.browser, pytest.mark.asyncio()]

_FIXTURE_ORIGIN = "https://mediatrace-fixture.test"


@pytest.fixture()
async def page() -> Any:
    manager = BrowserManager(headed=False)
    await manager.launch()
    try:
        yield await manager.new_page()
    finally:
        await manager.close()


async def _load_page(page: Page, body: str) -> None:
    async def handler(route: Route) -> None:
        await route.fulfill(status=200, content_type="text/html", body=body)

    await page.route("**/*", handler)
    await page.goto(_FIXTURE_ORIGIN)


async def _load_page_with_video(page: Page) -> None:
    await _load_page(
        page,
        '<html><body><video id="v" src="https://example.test/movie.mp4"></video></body></html>',
    )


class TestSnapshotElements:
    async def test_reflects_current_video_element_state(self, page: Page) -> None:
        detector = MediaDetector()
        await detector.inject(page)
        await _load_page_with_video(page)

        snapshot = await detector.snapshot_elements()
        element_evidence = [e for e in snapshot if e.kind == "media.element"]
        assert len(element_evidence) == 1
        assert element_evidence[0].fields["tagName"] == "video"
        assert element_evidence[0].fields["currentSrc"] == "https://example.test/movie.mp4"

    async def test_eme_api_availability_is_reported_as_protection_signal(self, page: Page) -> None:
        detector = MediaDetector()
        await detector.inject(page)
        await _load_page_with_video(page)

        snapshot = await detector.snapshot_elements()
        eme_signals = [
            e
            for e in snapshot
            if e.kind == "protection.signal"
            and e.fields.get("protectionStatus") == "EmeApiObserved"
        ]
        # Real Chromium exposes MediaKeySystemAccess in a secure-context navigation
        # (an HTTPS-routed origin here; about:blank/set_content() do not qualify).
        assert len(eme_signals) == 1
        assert eme_signals[0].fields["hasMediaKeySystemAccess"] is True

    async def test_no_page_returns_empty(self) -> None:
        detector = MediaDetector()
        assert await detector.snapshot_elements() == []


class TestCollectEvents:
    async def test_dispatched_dom_events_are_captured_as_delta(self, page: Page) -> None:
        detector = MediaDetector()
        await detector.inject(page)
        await _load_page_with_video(page)

        await page.evaluate("document.getElementById('v').dispatchEvent(new Event('canplay'))")
        events = await detector.collect_events()
        canplay = [e for e in events if e.kind == "media.canplay"]
        assert len(canplay) == 1

        # Delta semantics: a second call with no new activity returns nothing new.
        assert await detector.collect_events() == []

    async def test_encrypted_event_maps_to_protection_signal(self, page: Page) -> None:
        detector = MediaDetector()
        await detector.inject(page)
        await _load_page_with_video(page)

        await page.evaluate(
            "document.getElementById('v').dispatchEvent("
            "new MediaEncryptedEvent('encrypted', {initDataType: 'cenc'}))"
        )
        events = await detector.collect_events()
        signals = [
            e
            for e in events
            if e.kind == "protection.signal"
            and e.fields.get("protectionStatus") == "EncryptedMediaEventObserved"
        ]
        assert len(signals) == 1
        assert signals[0].fields["domEvent"] == "encrypted"
        assert signals[0].fields["initDataType"] == "cenc"

    async def test_dynamically_added_video_element_is_observed(self, page: Page) -> None:
        detector = MediaDetector()
        await detector.inject(page)
        await _load_page(page, "<html><body></body></html>")

        await page.evaluate(
            """
            const v = document.createElement('video');
            v.id = 'dynamic';
            v.src = 'https://example.test/dynamic.mp4';
            document.body.appendChild(v);
            """
        )
        # Give the MutationObserver a tick to attach listeners to the new element.
        await page.wait_for_timeout(50)
        await page.evaluate(
            "document.getElementById('dynamic').dispatchEvent(new Event('playing'))"
        )
        events = await detector.collect_events()
        assert any(e.kind == "media.playing" for e in events)

    async def test_no_page_returns_empty(self) -> None:
        detector = MediaDetector()
        assert await detector.collect_events() == []


class TestCollectOneShot:
    async def test_combines_events_and_snapshot(self, page: Page) -> None:
        detector = MediaDetector()
        await detector.inject(page)
        await _load_page_with_video(page)
        await page.evaluate("document.getElementById('v').dispatchEvent(new Event('waiting'))")

        evidence = await detector.collect()
        kinds = {e.kind for e in evidence}
        assert "media.waiting" in kinds
        assert "media.element" in kinds


class TestDetach:
    async def test_resets_state(self, page: Page) -> None:
        detector = MediaDetector()
        await detector.inject(page)
        await _load_page_with_video(page)
        await detector.collect()

        await detector.detach()
        assert detector.page is None
        assert await detector.collect_events() == []
        assert await detector.snapshot_elements() == []
