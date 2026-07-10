from __future__ import annotations

from typing import Any

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, Route

from mediatrace_worker.browser.manager import BrowserManager
from mediatrace_worker.browser.monitor import NetworkMonitor

pytestmark = [pytest.mark.browser, pytest.mark.asyncio()]

_FIXTURE_ORIGIN = "https://mediatrace-fixture.test"


async def _fulfill_html(route: Route, body: str = "<html><body>ok</body></html>") -> None:
    await route.fulfill(status=200, content_type="text/html", body=body)


@pytest.fixture()
async def page() -> Any:
    manager = BrowserManager(headed=False)
    await manager.launch()
    try:
        yield await manager.new_page()
    finally:
        await manager.close()


class TestMediaEvidence:
    async def test_media_content_type_response_is_recorded(self, page: Page) -> None:
        async def handler(route: Route) -> None:
            if route.request.url.endswith("/index.html"):
                await _fulfill_html(
                    route,
                    "<html><body><script>fetch('/stream.m3u8')</script></body></html>",
                )
            else:
                await route.fulfill(
                    status=200,
                    content_type="application/vnd.apple.mpegurl",
                    body="#EXTM3U\n",
                )

        await page.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")
        await page.wait_for_timeout(200)

        evidence = monitor.evidence()
        response_kinds = [e for e in evidence if e.kind == "network.response"]
        assert any(
            e.fields["contentType"] == "application/vnd.apple.mpegurl" for e in response_kinds
        )

    async def test_unrelated_request_is_not_recorded(self, page: Page) -> None:
        async def handler(route: Route) -> None:
            if route.request.url.endswith("/index.html"):
                await _fulfill_html(route)
            else:
                await route.fulfill(status=200, content_type="text/css", body="body{}")

        await page.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")

        # frame.navigation evidence is legitimately recorded for every navigation;
        # only network.request/network.response are gated by _is_media_request.
        assert not any(
            e.kind in ("network.request", "network.response") for e in monitor.evidence()
        )

    async def test_detach_stops_further_evidence_collection(self, page: Page) -> None:
        call_count = {"n": 0}

        async def handler(route: Route) -> None:
            call_count["n"] += 1
            if "video" in route.request.url:
                await route.fulfill(status=200, content_type="video/mp4", body=b"\x00")
            else:
                await _fulfill_html(
                    route, "<html><body><script>fetch('/a.mp4')</script></body></html>"
                )

        await page.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")
        await page.wait_for_timeout(200)
        recorded_before_detach = len(monitor.evidence())
        assert recorded_before_detach > 0

        monitor.detach()

        # Trigger a second, independent media-shaped request after detach(): if the
        # listeners were not actually removed from the page, this would add more
        # evidence to the (already-detached) monitor's internal buffer.
        await page.evaluate("fetch('/a.mp4').catch(() => {})")
        await page.wait_for_timeout(200)

        assert len(monitor._evidence) == recorded_before_detach  # pyright: ignore[reportPrivateUsage]


class TestProtectionSignals:
    async def test_license_keyword_url_flags_request_and_response(self, page: Page) -> None:
        async def handler(route: Route) -> None:
            if route.request.url.endswith("/index.html"):
                await _fulfill_html(
                    route,
                    "<html><body><script>fetch('/widevine-license', "
                    "{method: 'POST', body: 'x'})</script></body></html>",
                )
            else:
                await route.fulfill(
                    status=200, content_type="application/octet-stream", body=b"\x01"
                )

        await page.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")
        await page.wait_for_timeout(200)

        signals = [e for e in monitor.evidence() if e.kind == "protection.signal"]
        statuses = {e.fields["protectionStatus"] for e in signals}
        assert statuses == {"LicenseRequestObserved"}
        directions = {e.fields["direction"] for e in signals}
        assert directions == {"request", "response"}

    async def test_ordinary_url_does_not_flag_license(self, page: Page) -> None:
        async def handler(route: Route) -> None:
            await _fulfill_html(route)

        await page.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")

        assert not any(e.kind == "protection.signal" for e in monitor.evidence())


class TestHeaderRedaction:
    async def test_sensitive_response_headers_are_redacted(self, page: Page) -> None:
        async def handler(route: Route) -> None:
            if route.request.url.endswith("/index.html"):
                await _fulfill_html(
                    route, "<html><body><script>fetch('/video.mp4')</script></body></html>"
                )
            else:
                # Playwright/CDP does not surface Set-Cookie via response.all_headers()
                # at all (verified empirically), so this exercises the two sensitive
                # response headers that actually reach _on_response.
                await route.fulfill(
                    status=200,
                    content_type="video/mp4",
                    headers={"Authorization": "Bearer secret", "X-Api-Key": "topsecret"},
                    body=b"\x00",
                )

        await page.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")
        await page.wait_for_timeout(200)

        response = next(e for e in monitor.evidence() if e.kind == "network.response")
        headers = response.fields["headers"]
        assert headers.get("authorization") == "<redacted>"
        assert headers.get("x-api-key") == "<redacted>"


class TestPopupDownloadCrash:
    async def test_popup_open_is_recorded(self, page: Page) -> None:
        async def handler(route: Route) -> None:
            await _fulfill_html(route)

        await page.context.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")

        async with page.expect_popup():
            await page.evaluate(f"window.open('{_FIXTURE_ORIGIN}/popup', '_blank')")
        await page.wait_for_timeout(200)

        popups = [e for e in monitor.evidence() if e.kind == "page.popup"]
        assert len(popups) == 1
        assert "popup" in (popups[0].safeUrl or "")

    async def test_download_is_recorded_and_cancelled(self, page: Page) -> None:
        async def handler(route: Route) -> None:
            if route.request.url.endswith("/index.html"):
                await _fulfill_html(route)
            else:
                await route.fulfill(
                    status=200,
                    content_type="application/octet-stream",
                    headers={"content-disposition": 'attachment; filename="video.mp4"'},
                    body=b"\x00\x01",
                )

        await page.route("**/*", handler)
        monitor = NetworkMonitor()
        monitor.attach(page)
        await page.goto(f"{_FIXTURE_ORIGIN}/index.html")

        async with page.expect_download() as download_info:
            await page.evaluate(f"window.location = '{_FIXTURE_ORIGIN}/file.bin'")
        download = await download_info.value
        await page.wait_for_timeout(200)

        downloads = [e for e in monitor.evidence() if e.kind == "page.download"]
        assert len(downloads) == 1
        assert downloads[0].fields["cancelled"] is True
        assert downloads[0].fields["suggestedFilename"] == "video.mp4"
        with pytest.raises(PlaywrightError):
            await download.path()
