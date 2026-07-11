from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from mediatrace_worker.browser.manager import BrowserManager, ForbiddenChromiumArgument

pytestmark = pytest.mark.browser


class TestBrowserManagerLifecycle:
    @pytest.mark.asyncio()
    async def test_launch_new_page_close_ephemeral(self) -> None:
        manager = BrowserManager(headed=False)
        await manager.launch()
        try:
            page = await manager.new_page()
            await page.set_content("<html><body>hello</body></html>")
            assert await page.evaluate("document.body.textContent") == "hello"
        finally:
            await manager.close()

    @pytest.mark.asyncio()
    async def test_new_page_before_launch_raises(self) -> None:
        manager = BrowserManager(headed=False)
        with pytest.raises(RuntimeError):
            await manager.new_page()

    @pytest.mark.asyncio()
    async def test_close_before_launch_is_a_safe_noop(self) -> None:
        manager = BrowserManager(headed=False)
        await manager.close()

    @pytest.mark.asyncio()
    async def test_session_context_manager_launches_and_cleans_up(self) -> None:
        manager = BrowserManager(headed=False)
        async with manager.session() as (context, page):
            assert context is not None
            assert page is not None
            await page.set_content("<html></html>")
        # After the context manager exits, the manager must have released its
        # handles so a second launch()/close() cycle on the same instance works.
        assert manager._browser is None  # pyright: ignore[reportPrivateUsage]
        assert manager._context is None  # pyright: ignore[reportPrivateUsage]
        assert manager._pw is None  # pyright: ignore[reportPrivateUsage]

    @pytest.mark.asyncio()
    async def test_launch_with_named_profile_persists_to_disk(self, tmp_path: Path) -> None:
        profile_dir = tmp_path / "profile"
        profile_dir.mkdir()
        manager = BrowserManager(headed=False, profile_path=profile_dir)
        await manager.launch()
        try:
            page = await manager.new_page()
            await page.set_content("<html></html>")
        finally:
            await manager.close()
        # launch_persistent_context writes real Chromium profile state to user_data_dir.
        assert any(profile_dir.iterdir())


class TestBuildArgs:
    def test_extra_args_pass_through(self) -> None:
        manager = BrowserManager(extra_chromium_args=("--mute-audio",))
        assert manager._build_args() == ["--mute-audio"]  # pyright: ignore[reportPrivateUsage]

    def test_no_extra_args_is_empty(self) -> None:
        manager = BrowserManager()
        assert manager._build_args() == []  # pyright: ignore[reportPrivateUsage]

    @pytest.mark.parametrize(
        "forbidden_arg",
        [
            "--no-sandbox",
            "--disable-web-security",
            "--remote-debugging-port=9222",
            "--remote-debugging-address=0.0.0.0",
        ],
    )
    def test_rejects_forbidden_arguments(self, forbidden_arg: str) -> None:
        manager = BrowserManager(extra_chromium_args=(forbidden_arg,))
        with pytest.raises(ForbiddenChromiumArgument):
            manager._build_args()  # pyright: ignore[reportPrivateUsage]


class _FakePage:
    async def set_content(self, html: str) -> None:
        return None


class _FakeContext:
    async def new_page(self) -> _FakePage:
        return _FakePage()

    async def close(self) -> None:
        return None


class _FakeBrowser:
    async def new_context(self, **kwargs: Any) -> _FakeContext:
        return _FakeContext()

    async def close(self) -> None:
        return None


class _FakeChromium:
    """Records the kwargs BrowserManager passes to launch()/launch_persistent_context()."""

    def __init__(self) -> None:
        self.launch_calls: list[dict[str, Any]] = []
        self.launch_persistent_context_calls: list[dict[str, Any]] = []

    async def launch(self, **kwargs: Any) -> _FakeBrowser:
        self.launch_calls.append(kwargs)
        return _FakeBrowser()

    async def launch_persistent_context(self, **kwargs: Any) -> _FakeContext:
        self.launch_persistent_context_calls.append(kwargs)
        return _FakeContext()


class _FakePlaywright:
    def __init__(self, chromium: _FakeChromium) -> None:
        self.chromium = chromium

    async def stop(self) -> None:
        return None


class _FakeAsyncPlaywrightContextManager:
    """Stand-in for the object playwright.async_api.async_playwright() returns."""

    def __init__(self, chromium: _FakeChromium) -> None:
        self._chromium = chromium

    async def start(self) -> _FakePlaywright:
        return _FakePlaywright(self._chromium)


class TestDefaultLaunchSandboxing:
    """Regression coverage for the default (ephemeral, no named profile) launch path.

    Unlike the persistent-profile path (which passes chromium_sandbox=True via
    secure_persistent_context_options()), the default self._pw.chromium.launch(...)
    call previously omitted chromium_sandbox entirely. Playwright's own default for
    that option is False, which makes Playwright auto-inject --no-sandbox into the
    real Chromium invocation. These tests fake out playwright.async_api.async_playwright
    so they can assert on the exact kwargs BrowserManager passes, without needing a
    real Chromium binary.
    """

    @pytest.mark.asyncio()
    async def test_default_ephemeral_launch_passes_chromium_sandbox_true(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        chromium = _FakeChromium()
        monkeypatch.setattr(
            "playwright.async_api.async_playwright",
            lambda: _FakeAsyncPlaywrightContextManager(chromium),
        )
        manager = BrowserManager(headed=False)
        await manager.launch()
        try:
            assert len(chromium.launch_calls) == 1
            assert chromium.launch_calls[0]["chromium_sandbox"] is True
            assert chromium.launch_persistent_context_calls == []
        finally:
            await manager.close()

    @pytest.mark.asyncio()
    async def test_named_profile_launch_still_passes_chromium_sandbox_true(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        chromium = _FakeChromium()
        monkeypatch.setattr(
            "playwright.async_api.async_playwright",
            lambda: _FakeAsyncPlaywrightContextManager(chromium),
        )
        profile_dir = tmp_path / "profile"
        profile_dir.mkdir()
        manager = BrowserManager(headed=False, profile_path=profile_dir)
        await manager.launch()
        try:
            assert len(chromium.launch_persistent_context_calls) == 1
            assert chromium.launch_persistent_context_calls[0]["chromium_sandbox"] is True
            assert chromium.launch_calls == []
        finally:
            await manager.close()
