from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from pydantic import HttpUrl

from mediatrace_worker.adapters.base import AdapterError, BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.analyzers.orchestrator import AnalysisOrchestrator


def _context(url: str = "https://example.test/watch") -> AnalyzerContext:
    return AnalyzerContext(operationId="op-orchestrator-test", pageUrl=HttpUrl(url))


class _FakeAdapter(BaseAnalyzerAdapter):
    def __init__(
        self,
        adapter_id: str,
        *,
        candidates: list[MediaCandidate] | None = None,
        fail: bool = False,
        hang: bool = False,
    ) -> None:
        super().__init__()
        self.adapter_id = adapter_id
        self.host_patterns = ()
        self._candidates = candidates or []
        self._fail = fail
        self._hang = hang
        self.call_count = 0

    async def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        self.call_count += 1
        if self._hang:
            await asyncio.sleep(60)
            return
        if self._fail:
            yield self.error_to_evidence(
                AdapterError(engine=self.adapter_id, errorType="Boom", message="boom")
            )
            raise RuntimeError("boom")
        for candidate in self._candidates:
            yield self.candidate_to_evidence(candidate)


def _candidate(engine: str, **overrides: object) -> MediaCandidate:
    defaults: dict[str, object] = {
        "sourceUrl": HttpUrl("https://cdn.example.com/a.mp4"),
        "mediaType": "mp4",
        "engine": engine,
        "codec": "avc1.640028",
        "width": 1280,
        "height": 720,
    }
    defaults.update(overrides)
    return MediaCandidate(**defaults)  # type: ignore[arg-type]


async def _drain(
    orchestrator: AnalysisOrchestrator, context: AnalyzerContext
) -> list[AnalyzerEvidence]:
    return [item async for item in orchestrator.run(context)]


class TestEarlyExit:
    @pytest.mark.asyncio()
    async def test_good_candidate_from_extractor_chain_skips_browser(self) -> None:
        ytdlp = _FakeAdapter("yt-dlp", candidates=[_candidate("yt-dlp")])
        browser_calls = {"n": 0}

        def browser_factory() -> BaseAnalyzerAdapter:
            browser_calls["n"] += 1
            return _FakeAdapter("browser")

        orchestrator = AnalysisOrchestrator(
            extractor_chain=[ytdlp],
            static_html_analyzer=None,
            browser_analyzer_factory=browser_factory,
        )
        await _drain(orchestrator, _context())
        assert browser_calls["n"] == 0

    @pytest.mark.asyncio()
    async def test_no_candidates_runs_browser(self) -> None:
        ytdlp = _FakeAdapter("yt-dlp", candidates=[])
        browser_calls = {"n": 0}

        def browser_factory() -> BaseAnalyzerAdapter:
            browser_calls["n"] += 1
            return _FakeAdapter("browser", candidates=[_candidate("browser")])

        orchestrator = AnalysisOrchestrator(
            extractor_chain=[ytdlp],
            static_html_analyzer=None,
            browser_analyzer_factory=browser_factory,
        )
        await _drain(orchestrator, _context())
        assert browser_calls["n"] == 1

    @pytest.mark.asyncio()
    async def test_force_browser_runs_even_with_good_candidates(self) -> None:
        ytdlp = _FakeAdapter("yt-dlp", candidates=[_candidate("yt-dlp")])
        browser_calls = {"n": 0}

        def browser_factory() -> BaseAnalyzerAdapter:
            browser_calls["n"] += 1
            return _FakeAdapter("browser")

        orchestrator = AnalysisOrchestrator(
            extractor_chain=[ytdlp],
            static_html_analyzer=None,
            browser_analyzer_factory=browser_factory,
        )
        context = AnalyzerContext(
            operationId="op-force", pageUrl=HttpUrl("https://example.test/watch"), forceBrowser=True
        )
        await _drain(orchestrator, context)
        assert browser_calls["n"] == 1

    @pytest.mark.asyncio()
    async def test_only_protected_candidates_runs_browser(self) -> None:
        ytdlp = _FakeAdapter("hls", candidates=[_candidate("hls", protected=True)])
        browser_calls = {"n": 0}

        def browser_factory() -> BaseAnalyzerAdapter:
            browser_calls["n"] += 1
            return _FakeAdapter("browser")

        orchestrator = AnalysisOrchestrator(
            extractor_chain=[ytdlp],
            static_html_analyzer=None,
            browser_analyzer_factory=browser_factory,
        )
        await _drain(orchestrator, _context())
        assert browser_calls["n"] == 1


class _FakeAnalyzer:
    """A plain ``Analyzer`` (no ``BaseAnalyzerAdapter``) - mirrors DeclarativeRuleAnalyzer's
    shape (only ``.id``/``.analyze()``, no ``adapter_id``) to exercise _run_stage's
    duck-typed analyzer-id lookup.
    """

    def __init__(
        self, id_: str, *, candidates: list[MediaCandidate] | None = None, fail: bool = False
    ) -> None:
        self._id = id_
        self._candidates = candidates or []
        self._fail = fail
        self.call_count = 0

    @property
    def id(self) -> str:
        return self._id

    async def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        self.call_count += 1
        if self._fail:
            yield AnalyzerEvidence(
                engine=self._id, kind="engine.failure", fields={"exceptionType": "Boom"}
            )
            raise RuntimeError("boom")
        for candidate in self._candidates:
            yield AnalyzerEvidence(
                engine=self._id, kind="candidate", fields=candidate.model_dump(mode="json")
            )


class TestDeclarativeRuleStage:
    @pytest.mark.asyncio()
    async def test_declarative_rule_candidate_counts_toward_early_exit_and_skips_browser(
        self,
    ) -> None:
        site_rule = _FakeAnalyzer("site-rule", candidates=[_candidate("site-rule")])
        browser_calls = {"n": 0}

        def browser_factory() -> BaseAnalyzerAdapter:
            browser_calls["n"] += 1
            return _FakeAdapter("browser")

        orchestrator = AnalysisOrchestrator(
            extractor_chain=[],
            static_html_analyzer=None,
            declarative_rule_analyzer=site_rule,
            browser_analyzer_factory=browser_factory,
        )
        events = await _drain(orchestrator, _context())
        assert site_rule.call_count == 1
        assert browser_calls["n"] == 0
        assert any(e.kind == "candidate" and e.fields["engine"] == "site-rule" for e in events)

    @pytest.mark.asyncio()
    async def test_declarative_rule_failure_does_not_block_browser_stage(self) -> None:
        site_rule = _FakeAnalyzer("site-rule", fail=True)
        browser_calls = {"n": 0}

        def browser_factory() -> BaseAnalyzerAdapter:
            browser_calls["n"] += 1
            return _FakeAdapter("browser", candidates=[_candidate("browser")])

        orchestrator = AnalysisOrchestrator(
            extractor_chain=[],
            static_html_analyzer=None,
            declarative_rule_analyzer=site_rule,
            browser_analyzer_factory=browser_factory,
        )
        events = await _drain(orchestrator, _context())

        assert site_rule.call_count == 1
        assert browser_calls["n"] == 1

        snapshot = events[-1].fields
        stage_runs = snapshot["stageRuns"]
        assert any(
            s["analyzer"] == "SiteAdapter" and s["outcome"] == "FatalFailure" for s in stage_runs
        )


class TestManifestRouting:
    @pytest.mark.asyncio()
    async def test_m3u8_url_routes_to_hls_analyzer_only(self) -> None:
        hls = _FakeAdapter("hls", candidates=[_candidate("hls")])
        ytdlp = _FakeAdapter("yt-dlp", candidates=[_candidate("yt-dlp")])
        orchestrator = AnalysisOrchestrator(
            extractor_chain=[ytdlp],
            static_html_analyzer=None,
            manifest_analyzers={"hls": hls},
        )
        await _drain(orchestrator, _context("https://cdn.example.com/master.m3u8"))
        assert hls.call_count == 1
        assert ytdlp.call_count == 0

    @pytest.mark.asyncio()
    async def test_mpd_url_routes_to_dash_analyzer_only(self) -> None:
        dash = _FakeAdapter("dash", candidates=[_candidate("dash")])
        ytdlp = _FakeAdapter("yt-dlp", candidates=[_candidate("yt-dlp")])
        orchestrator = AnalysisOrchestrator(
            extractor_chain=[ytdlp],
            static_html_analyzer=None,
            manifest_analyzers={"dash": dash},
        )
        await _drain(orchestrator, _context("https://cdn.example.com/stream.mpd"))
        assert dash.call_count == 1
        assert ytdlp.call_count == 0


class TestStageRunsAndSnapshot:
    @pytest.mark.asyncio()
    async def test_final_evidence_is_analysis_snapshot(self) -> None:
        ytdlp = _FakeAdapter("yt-dlp", candidates=[_candidate("yt-dlp")])
        orchestrator = AnalysisOrchestrator(extractor_chain=[ytdlp], static_html_analyzer=None)
        events = await _drain(orchestrator, _context())
        assert events[-1].kind == "analysis.snapshot"
        assert events[-1].fields["state"] == "Completed"
        assert len(events[-1].fields["candidates"]) == 1

    @pytest.mark.asyncio()
    async def test_failing_stage_produces_fatal_failure_stage_run_and_continues(self) -> None:
        broken = _FakeAdapter("yt-dlp", fail=True)
        streamlink = _FakeAdapter("streamlink", candidates=[_candidate("streamlink")])
        orchestrator = AnalysisOrchestrator(
            extractor_chain=[broken, streamlink], static_html_analyzer=None
        )
        events = await _drain(orchestrator, _context())
        snapshot = events[-1].fields
        stage_runs = snapshot["stageRuns"]
        assert any(s["analyzer"] == "YtDlp" and s["outcome"] == "FatalFailure" for s in stage_runs)
        assert any(
            s["analyzer"] == "Streamlink" and s["outcome"] == "SucceededWithCandidates"
            for s in stage_runs
        )
        assert len(snapshot["candidates"]) == 1

    @pytest.mark.asyncio()
    async def test_no_stages_run_state_is_failed(self) -> None:
        orchestrator = AnalysisOrchestrator(
            extractor_chain=[], static_html_analyzer=None, manifest_analyzers={}
        )
        events = await _drain(orchestrator, _context("https://cdn.example.com/no-match.mpd"))
        assert events[-1].fields["state"] == "Failed"

    @pytest.mark.asyncio()
    async def test_protected_only_candidates_yield_protected_state(self) -> None:
        hls = _FakeAdapter("hls", candidates=[_candidate("hls", protected=True)])
        orchestrator = AnalysisOrchestrator(
            extractor_chain=[hls], static_html_analyzer=None, browser_analyzer_factory=None
        )
        events = await _drain(orchestrator, _context())
        assert events[-1].fields["state"] == "ProtectedMediaDetected"


class TestCandidateSourceUrlEvidence:
    @pytest.mark.asyncio()
    async def test_emits_sourceUrl_evidence_matching_final_candidate_id(self) -> None:
        raw_url = "https://cdn.example.com/raw.mp4?token=super-secret-signed-value"
        ytdlp = _FakeAdapter(
            "yt-dlp", candidates=[_candidate("yt-dlp", sourceUrl=HttpUrl(raw_url))]
        )
        orchestrator = AnalysisOrchestrator(extractor_chain=[ytdlp], static_html_analyzer=None)
        events = await _drain(orchestrator, _context())

        source_url_events = [e for e in events if e.kind == "candidate.sourceUrl"]
        assert len(source_url_events) == 1
        assert source_url_events[0].fields["sourceUrl"] == raw_url

        snapshot = events[-1].fields
        assert snapshot["candidates"][0]["id"] == source_url_events[0].fields["candidateId"]
        # The persisted candidate only ever carries a redacted display URL - the raw
        # URL is exclusively available through the transient sourceUrl evidence event.
        assert snapshot["candidates"][0]["displayUrl"] != source_url_events[0].fields["sourceUrl"]

    @pytest.mark.asyncio()
    async def test_no_candidates_emits_no_sourceUrl_evidence(self) -> None:
        ytdlp = _FakeAdapter("yt-dlp", candidates=[])
        orchestrator = AnalysisOrchestrator(extractor_chain=[ytdlp], static_html_analyzer=None)
        events = await _drain(orchestrator, _context())

        assert not [e for e in events if e.kind == "candidate.sourceUrl"]


class TestCancellation:
    @pytest.mark.asyncio()
    async def test_cancellation_mid_stage_yields_cancelled_snapshot_then_propagates(self) -> None:
        hanging = _FakeAdapter("yt-dlp", hang=True)
        orchestrator = AnalysisOrchestrator(extractor_chain=[hanging], static_html_analyzer=None)
        gen = orchestrator.run(_context())

        launch_task = asyncio.ensure_future(gen.__anext__())
        await asyncio.sleep(0.05)
        launch_task.cancel()

        # Empirically verified generator semantics: the very __anext__() call that
        # receives the cancellation returns normally with whatever the generator's
        # finally block yields (here, the Cancelled-state snapshot) - it does NOT
        # itself raise CancelledError. The pending CancelledError only surfaces on
        # the *next* resume, once the finally block has finished running.
        final = await launch_task
        assert final.kind == "analysis.snapshot"
        assert final.fields["state"] == "Cancelled"

        with pytest.raises(asyncio.CancelledError):
            await gen.__anext__()
