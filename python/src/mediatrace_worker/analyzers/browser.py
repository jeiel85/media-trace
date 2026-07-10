from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.browser.manager import BrowserManager
from mediatrace_worker.browser.media import MediaDetector
from mediatrace_worker.browser.monitor import NetworkMonitor
from mediatrace_worker.browser.profile_manager import ProfileManager

_DEFAULT_QUIET_WINDOW_MS = 5_000
_DEFAULT_HARD_CAP_MS = 30_000
_POLL_INTERVAL_MS = 500


@dataclass
class BrowserAnalyzer:
    id: str = "browser"
    headed: bool = False
    quiet_window_ms: int = _DEFAULT_QUIET_WINDOW_MS
    hard_cap_ms: int = _DEFAULT_HARD_CAP_MS
    profile_manager: ProfileManager | None = None
    profile_id: str | None = None
    _manager: BrowserManager | None = field(default=None, repr=False)
    _monitor: NetworkMonitor = field(default_factory=NetworkMonitor, repr=False)
    _detector: MediaDetector = field(default_factory=MediaDetector, repr=False)
    _page: Any = field(default=None, repr=False)
    # Guards MediaDetector access: rescan() can be called concurrently (via
    # browser.rescan) while _wait_for_media()'s poll loop is also mid-flight. Both
    # read-then-clear the page's delta event buffer across an await boundary
    # (page.evaluate round-trips), so without this lock two interleaved callers can
    # each observe and report the same events, duplicating evidence.
    _detector_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        yield AnalyzerEvidence(engine=self.id, kind="progress", fields={"phase": "launching"})

        profile_path = None
        if self.profile_id is not None:
            if self.profile_manager is None:
                raise ValueError("profile_id was set without a profile_manager")
            profile_path = self.profile_manager.resolve_named_profile(self.profile_id)

        self._manager = BrowserManager(headed=self.headed, profile_path=profile_path)
        await self._manager.launch()
        try:
            page = await self._manager.new_page()
            self._page = page
            self._monitor.attach(page)
            await self._detector.inject(page)

            yield AnalyzerEvidence(engine=self.id, kind="progress", fields={"phase": "navigating"})

            try:
                await page.goto(
                    str(context.pageUrl),
                    wait_until="domcontentloaded",
                    timeout=self._manager.timeout_ms,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                yield AnalyzerEvidence(
                    engine=self.id,
                    kind="progress",
                    fields={"phase": "navigation_failed", "error": type(exc).__name__},
                )
                return

            yield AnalyzerEvidence(engine=self.id, kind="progress", fields={"phase": "monitoring"})

            for item in await self._wait_for_media():
                yield item

            yield AnalyzerEvidence(engine=self.id, kind="progress", fields={"phase": "complete"})
        finally:
            self._monitor.detach()
            await self._detector.detach()
            self._page = None
            await self._manager.close()
            self._manager = None

    async def rescan(self) -> list[AnalyzerEvidence]:
        """On-demand full evidence collection (MT-063), independent of the poll loop.

        Callable mid-session (e.g. in response to a user-triggered "rescan" action)
        while the page from the current ``analyze()`` call is still open.
        """
        if self._page is None:
            raise RuntimeError("rescan() requires an active analyze() session")
        async with self._detector_lock:
            network = self._monitor.evidence()
            self._monitor.clear()
            media = await self._detector.collect()
        return [*network, *media]

    async def _wait_for_media(self) -> list[AnalyzerEvidence]:
        elapsed_ms = 0
        last_event_count = 0
        quiet_start_ms = 0
        accumulated: list[AnalyzerEvidence] = []

        while elapsed_ms < self.hard_cap_ms:
            await asyncio.sleep(_POLL_INTERVAL_MS / 1000)
            elapsed_ms += _POLL_INTERVAL_MS

            async with self._detector_lock:
                delta_events = await self._detector.collect_events()
                network_evidence = self._monitor.evidence()
                self._monitor.clear()
            accumulated.extend(network_evidence)
            accumulated.extend(delta_events)

            if len(delta_events) != last_event_count:
                last_event_count = len(delta_events)
                quiet_start_ms = elapsed_ms
            elif elapsed_ms - quiet_start_ms >= self.quiet_window_ms:
                break

        async with self._detector_lock:
            accumulated.extend(self._monitor.evidence())
            self._monitor.clear()
            accumulated.extend(await self._detector.snapshot_elements())
        return accumulated
