from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import cast

import pytest
from playwright.async_api import BrowserContext, Route
from pydantic import HttpUrl

from mediatrace_worker.analyzers.browser import BrowserAnalyzer
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.browser.profile_manager import ProfileManager

pytestmark = [pytest.mark.browser, pytest.mark.asyncio()]

_FIXTURE_ORIGIN = "https://mediatrace-fixture.test"

# A page that fires one media event immediately and a second one ~700ms later (spanning
# two 500ms poll intervals), and fetches a second "video/mp4" resource on the same
# delay - together these exercise evidence accumulation across multiple poll
# iterations, not just whatever the final interval happens to see.
_DELAYED_ACTIVITY_HTML = """
<html><body>
<video id="v" src="https://example.test/movie.mp4"></video>
<script>
  document.getElementById('v').dispatchEvent(new Event('canplay'));
  setTimeout(() => {
    document.getElementById('v').dispatchEvent(new Event('playing'));
    fetch('/late.mp4').catch(() => {});
  }, 700);
</script>
</body></html>
"""


def _context(url: str = f"{_FIXTURE_ORIGIN}/index.html") -> AnalyzerContext:
    return AnalyzerContext(operationId="op-browser-test", pageUrl=HttpUrl(url))


def _start(analyzer: BrowserAnalyzer, url: str | None = None) -> AsyncGenerator[AnalyzerEvidence]:
    context = _context(url) if url is not None else _context()
    # analyze() is declared -> AsyncIterator[AnalyzerEvidence] (the Analyzer protocol
    # shape), but every concrete analyzer in this codebase implements it as an async
    # generator function (it contains `yield`), so the real runtime object always
    # supports __anext__/aclose - see adapters/base.py for the same convention.
    return cast("AsyncGenerator[AnalyzerEvidence]", analyzer.analyze(context))


async def _route_delayed_activity_page(context: BrowserContext) -> None:
    async def handler(route: Route) -> None:
        if route.request.url.endswith("/late.mp4"):
            await route.fulfill(status=200, content_type="video/mp4", body=b"\x00")
        else:
            await route.fulfill(status=200, content_type="text/html", body=_DELAYED_ACTIVITY_HTML)

    await context.route("**/*", handler)


async def _advance_to_navigating(
    analyzer: BrowserAnalyzer, gen: AsyncGenerator[AnalyzerEvidence]
) -> None:
    """Step the analyze() generator to just past manager/page creation.

    ``analyze()`` yields "launching" *before* creating ``self._manager``, and yields
    "navigating" only after the manager/page/monitor/detector are all wired up but
    *before* calling ``page.goto()``. Routing must happen in this window: any earlier
    and ``self._manager`` doesn't exist yet, any later and ``goto()`` has already been
    called against an unrouted page.
    """
    launching = await gen.__anext__()
    assert launching.fields["phase"] == "launching"
    navigating = await gen.__anext__()
    assert navigating.fields["phase"] == "navigating"
    assert analyzer._manager is not None  # pyright: ignore[reportPrivateUsage]


class TestAnalyzeHappyPath:
    async def test_progress_phases_and_evidence_across_multiple_poll_intervals(self) -> None:
        analyzer = BrowserAnalyzer(quiet_window_ms=600, hard_cap_ms=5_000)
        gen = _start(analyzer)
        events: list[AnalyzerEvidence] = []

        await _advance_to_navigating(analyzer, gen)
        await _route_delayed_activity_page(analyzer._manager._context)  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]

        async for item in gen:
            events.append(item)

        phases = [e.fields["phase"] for e in events if e.kind == "progress"]
        assert phases == ["monitoring", "complete"]

        kinds = {e.kind for e in events}
        assert "media.canplay" in kinds
        assert "media.playing" in kinds
        assert "network.response" in kinds
        assert "media.element" in kinds

        # The evidence-loss regression this guards against: canplay fires in the
        # first poll interval and playing/late.mp4 fire ~700ms later (a different
        # interval) - both must survive to the final accumulated evidence.
        response_urls = [e.safeUrl for e in events if e.kind == "network.response" and e.safeUrl]
        assert any(url and url.endswith("/late.mp4") for url in response_urls)

    async def test_cleanup_runs_after_normal_completion(self) -> None:
        analyzer = BrowserAnalyzer(quiet_window_ms=300, hard_cap_ms=1_000)
        gen = _start(analyzer)
        await _advance_to_navigating(analyzer, gen)
        await _route_delayed_activity_page(analyzer._manager._context)  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]
        async for _ in gen:
            pass

        assert analyzer._manager is None  # pyright: ignore[reportPrivateUsage]
        assert analyzer._page is None  # pyright: ignore[reportPrivateUsage]


class TestNavigationFailure:
    async def test_navigation_failure_yields_failure_phase_and_still_cleans_up(self) -> None:
        analyzer = BrowserAnalyzer()
        analyzer.hard_cap_ms = 1_000
        # No route is registered for this origin at all, so goto() fails/times out.
        gen = _start(analyzer, "https://mediatrace-unrouted.test/nothing")
        events = [item async for item in gen]

        phases = [e.fields["phase"] for e in events if e.kind == "progress"]
        assert phases[-1] == "navigation_failed"
        assert analyzer._manager is None  # pyright: ignore[reportPrivateUsage]


class TestCancellation:
    async def test_cancelling_mid_analysis_still_closes_the_browser(self) -> None:
        analyzer = BrowserAnalyzer(quiet_window_ms=10_000, hard_cap_ms=30_000)
        gen = _start(analyzer)
        await _advance_to_navigating(analyzer, gen)
        await _route_delayed_activity_page(analyzer._manager._context)  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]
        # Advance into the "monitoring" phase so the poll loop is actively running.
        monitoring = await gen.__anext__()
        assert monitoring.fields["phase"] == "monitoring"

        manager = analyzer._manager  # pyright: ignore[reportPrivateUsage]
        assert manager is not None
        browser = manager._browser  # pyright: ignore[reportPrivateUsage]
        assert browser is not None

        await gen.aclose()

        assert analyzer._manager is None  # pyright: ignore[reportPrivateUsage]
        assert not browser.is_connected()


class TestRescan:
    async def test_rescan_without_active_session_raises(self) -> None:
        analyzer = BrowserAnalyzer()
        with pytest.raises(RuntimeError):
            await analyzer.rescan()

    async def test_rescan_returns_fresh_evidence_mid_session(self) -> None:
        analyzer = BrowserAnalyzer(quiet_window_ms=10_000, hard_cap_ms=30_000)
        gen = _start(analyzer)
        await _advance_to_navigating(analyzer, gen)
        await _route_delayed_activity_page(analyzer._manager._context)  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]
        monitoring = await gen.__anext__()
        assert monitoring.fields["phase"] == "monitoring"

        evidence = await analyzer.rescan()
        assert any(e.kind == "media.element" for e in evidence)

        await gen.aclose()


class TestNamedProfile:
    async def test_analyze_with_profile_id_persists_profile_to_disk(self, tmp_path: Path) -> None:
        profile_manager = ProfileManager(profiles_root=tmp_path / "profiles")
        analyzer = BrowserAnalyzer(
            quiet_window_ms=300,
            hard_cap_ms=1_000,
            profile_manager=profile_manager,
            profile_id="test-profile",
        )
        gen = _start(analyzer)
        await _advance_to_navigating(analyzer, gen)
        await _route_delayed_activity_page(analyzer._manager._context)  # pyright: ignore[reportOptionalMemberAccess, reportPrivateUsage]
        async for _ in gen:
            pass

        profile_dir = profile_manager.resolve_named_profile("test-profile")
        assert any(profile_dir.iterdir())

    async def test_profile_id_without_manager_raises(self) -> None:
        analyzer = BrowserAnalyzer(profile_id="orphan")
        gen = _start(analyzer)
        with pytest.raises(ValueError, match="profile_manager"):
            async for _ in gen:
                pass
