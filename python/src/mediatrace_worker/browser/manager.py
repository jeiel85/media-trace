from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mediatrace_worker.browser.security_defaults import (
    FORBIDDEN_CHROMIUM_ARGUMENTS,
    secure_persistent_context_options,
)


class ForbiddenChromiumArgument(ValueError):
    pass


@dataclass
class BrowserManager:
    headed: bool = False
    profile_path: Path | None = None
    browser_env: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    extra_chromium_args: tuple[str, ...] = ()
    timeout_ms: int = 30_000
    _pw: Any = field(default=None, repr=False)
    _browser: Any = field(default=None, repr=False)
    _context: Any = field(default=None, repr=False)

    async def launch(self) -> None:
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()

        args = self._build_args()
        if self.profile_path is not None:
            opts = secure_persistent_context_options(
                profile_path=self.profile_path,
                headed=self.headed,
                browser_env=self.browser_env,
            )
            self._context = await self._pw.chromium.launch_persistent_context(
                **opts,
                args=args,
            )
        else:
            self._browser = await self._pw.chromium.launch(
                headless=not self.headed,
                args=args,
                env=self.browser_env or None,
                chromium_sandbox=True,
            )
            # chromium_sandbox is a launch()-time option, not a new_context() option
            # (Browser.new_context() has no such parameter). Playwright's own default
            # for chromium_sandbox is False, which makes it auto-inject --no-sandbox
            # into the real Chromium invocation, so the sandbox must be requested
            # explicitly above; FORBIDDEN_CHROMIUM_ARGUMENTS only rejects --no-sandbox
            # if a caller tries to pass it via extra_chromium_args and has no effect on
            # Playwright's internally-injected default arguments.
            self._context = await self._browser.new_context(
                accept_downloads=False,
                ignore_https_errors=False,
                bypass_csp=False,
                service_workers="block",
            )

    async def new_page(self) -> Any:
        if self._context is None:
            raise RuntimeError("BrowserManager.launch() must be called before new_page()")
        return await self._context.new_page()

    async def close(self) -> None:
        if self._context is not None:
            with suppress(Exception):
                await self._context.close()
            self._context = None
        if self._browser is not None:
            with suppress(Exception):
                await self._browser.close()
            self._browser = None
        if self._pw is not None:
            with suppress(Exception):
                await self._pw.stop()
            self._pw = None

    def _build_args(self) -> list[str]:
        for arg in self.extra_chromium_args:
            head = arg.split("=", 1)[0]
            if head in FORBIDDEN_CHROMIUM_ARGUMENTS:
                raise ForbiddenChromiumArgument(f"forbidden Chromium argument: {arg!r}")
        return list(self.extra_chromium_args)

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[tuple[Any, Any]]:
        await self.launch()
        page = await self.new_page()
        try:
            yield self._context, page
        finally:
            await self.close()
