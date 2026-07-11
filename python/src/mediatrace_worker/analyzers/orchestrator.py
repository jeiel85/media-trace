from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from mediatrace_worker.adapters.base import BaseAnalyzerAdapter, MediaCandidate
from mediatrace_worker.analyzers.contracts import Analyzer, AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.analyzers.fingerprint import build_candidate_groups
from mediatrace_worker.analyzers.protection_gate import PROTECTION_NONE, assess_protection
from mediatrace_worker.analyzers.result_builder import (
    StageRun,
    analyzer_enum_for,
    build_analysis_result,
    build_failure_error,
)
from mediatrace_worker.analyzers.scoring import ScoredCandidate, score_candidate_group

# A group must clear this score to count as "good enough" for early-exit purposes -
# deliberately modest (roughly: a purpose-built engine found it, that's it) so browser
# fallback is reserved for genuinely inconclusive extractor/static results.
_EARLY_EXIT_MIN_SCORE = 100

_MANIFEST_ANALYZER_SUFFIXES: dict[str, str] = {
    ".m3u8": "hls",
    ".mpd": "dash",
}


@dataclass(slots=True)
class AnalysisOrchestrator:
    """Ties GOAL4-6 analyzers together into one candidate-producing pass (MT-073).

    Scope of this v1 orchestrator (documented, not an oversight):
    - A pageUrl ending in .m3u8/.mpd is treated as a direct manifest analysis (HLS/DASH
      adapter only) - discovering a manifest URL mid-page and re-fetching it through
      HlsAdapter/DashAdapter for deeper inspection is left to a future GOAL.
    - Otherwise: run the extractor chain (yt-dlp, then Streamlink) and the static-html
      analyzer unconditionally, then the browser analyzer only if early-exit does not
      apply (see _should_skip_browser) or context.forceBrowser is set.
    """

    extractor_chain: list[BaseAnalyzerAdapter]
    static_html_analyzer: BaseAnalyzerAdapter | None
    declarative_rule_analyzer: Analyzer | None = None
    manifest_analyzers: dict[str, BaseAnalyzerAdapter] = field(
        default_factory=lambda: dict[str, BaseAnalyzerAdapter]()
    )
    browser_analyzer_factory: Callable[[], BaseAnalyzerAdapter] | None = None
    tool_versions: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    configuration_fingerprint: str = "0" * 64

    async def run(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        created_at = datetime.now(UTC)
        analysis_job_id = context.operationId
        candidates: list[MediaCandidate] = []
        page_evidence: list[AnalyzerEvidence] = []
        stage_runs: list[StageRun] = []
        cancelled = False

        try:
            manifest_analyzer = self._manifest_analyzer_for(str(context.pageUrl))
            if manifest_analyzer is not None:
                async for item in self._run_stage(
                    manifest_analyzer, context, candidates, stage_runs
                ):
                    page_evidence.append(item)
                    yield item
            else:
                for adapter in self.extractor_chain:
                    async for item in self._run_stage(adapter, context, candidates, stage_runs):
                        page_evidence.append(item)
                        yield item

                if self.static_html_analyzer is not None:
                    async for item in self._run_stage(
                        self.static_html_analyzer, context, candidates, stage_runs
                    ):
                        page_evidence.append(item)
                        yield item

                if self.declarative_rule_analyzer is not None:
                    async for item in self._run_stage(
                        self.declarative_rule_analyzer, context, candidates, stage_runs
                    ):
                        page_evidence.append(item)
                        yield item

                if self.browser_analyzer_factory is not None and (
                    context.forceBrowser or self._should_run_browser(candidates, page_evidence)
                ):
                    browser_analyzer = self.browser_analyzer_factory()
                    async for item in self._run_stage(
                        browser_analyzer, context, candidates, stage_runs
                    ):
                        page_evidence.append(item)
                        yield item
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            groups = build_candidate_groups(candidates)
            scored_with_status: list[tuple[ScoredCandidate, str]] = []
            for group in groups:
                protection = assess_protection(group, page_evidence)
                scored = score_candidate_group(group, protection)
                scored_with_status.append((scored, protection.status))

            candidate_ids = [str(uuid.uuid4()) for _ in scored_with_status]
            for candidate_id, (scored, _status) in zip(
                candidate_ids, scored_with_status, strict=True
            ):
                # Raw, unredacted source URL - crosses the wire only in this transient
                # evidence event (never in the persisted/redacted snapshot below) so the
                # host can mint a SecretStore reference for this exact candidate id
                # before it ever sees the terminal event (ADR 0007 / 03-domain-model.md
                # section 13: "the host derives WorkerExecutionRequestV1... The Python
                # worker never receives [DownloadPlan] directly").
                yield AnalyzerEvidence(
                    engine="orchestrator",
                    kind="candidate.sourceUrl",
                    fields={
                        "candidateId": candidate_id,
                        "sourceUrl": str(scored.group.primary.sourceUrl),
                    },
                )

            if cancelled:
                state = "Cancelled"
            elif not stage_runs:
                state = "Failed"
            elif any(status != PROTECTION_NONE for _s, status in scored_with_status) and not any(
                status == PROTECTION_NONE for _s, status in scored_with_status
            ):
                state = "ProtectedMediaDetected"
            elif all(run.outcome in ("FatalFailure", "RecoverableFailure") for run in stage_runs):
                state = "Failed"
            else:
                state = "Completed"

            snapshot = build_analysis_result(
                analysis_job_id=analysis_job_id,
                page_url=str(context.pageUrl),
                secret_lease_id=context.secretLeaseId,
                state=state,
                scored_candidates=scored_with_status,
                stage_runs=stage_runs,
                tool_versions=self.tool_versions,
                configuration_fingerprint=self.configuration_fingerprint,
                created_at_utc=created_at,
                completed_at_utc=datetime.now(UTC),
                error=build_failure_error(stage_runs) if state == "Failed" else None,
                candidate_ids=candidate_ids,
            )
            yield AnalyzerEvidence(engine="orchestrator", kind="analysis.snapshot", fields=snapshot)

    def _manifest_analyzer_for(self, url: str) -> BaseAnalyzerAdapter | None:
        lowered = url.lower()
        for suffix, key in _MANIFEST_ANALYZER_SUFFIXES.items():
            if lowered.endswith(suffix):
                return self.manifest_analyzers.get(key)
        return None

    def _should_run_browser(
        self, candidates: list[MediaCandidate], page_evidence: list[AnalyzerEvidence]
    ) -> bool:
        if not candidates:
            return True
        groups = build_candidate_groups(candidates)
        for group in groups:
            protection = assess_protection(group, page_evidence)
            if protection.status != PROTECTION_NONE:
                continue
            scored = score_candidate_group(group, protection)
            if scored.score >= _EARLY_EXIT_MIN_SCORE:
                return False
        return True

    async def _run_stage(
        self,
        analyzer: Analyzer,
        context: AnalyzerContext,
        candidates: list[MediaCandidate],
        stage_runs: list[StageRun],
    ) -> AsyncIterator[AnalyzerEvidence]:
        # BaseAnalyzerAdapter subclasses carry adapter_id (their StageRun.analyzer enum
        # key, see result_builder.analyzer_enum_for); a plain Analyzer (e.g.
        # DeclarativeRuleAnalyzer) only has .id - falls back to the unrecognized-id
        # "SiteAdapter" enum value, which is the documented default for that case.
        analyzer_id = getattr(analyzer, "adapter_id", None) or analyzer.id
        started_at = datetime.now(UTC)
        started_perf = time.perf_counter()
        found_candidate = False
        found_failure = False
        error_code: str | None = None
        try:
            async for evidence in analyzer.analyze(context):
                yield evidence
                if evidence.kind == "candidate":
                    found_candidate = True
                    candidates.append(MediaCandidate.model_validate(evidence.fields))
                elif evidence.kind == "engine.failure":
                    found_failure = True
                    raw_code = evidence.fields.get("errorType")
                    error_code = raw_code if isinstance(raw_code, str) else None
        except asyncio.CancelledError:
            stage_runs.append(
                StageRun(
                    analyzer=analyzer_enum_for(analyzer_id),
                    outcome="Cancelled",
                    started_at_utc=started_at,
                    elapsed_ms=int((time.perf_counter() - started_perf) * 1000),
                )
            )
            raise
        except Exception as exc:
            stage_runs.append(
                StageRun(
                    analyzer=analyzer_enum_for(analyzer_id),
                    outcome="FatalFailure",
                    started_at_utc=started_at,
                    elapsed_ms=int((time.perf_counter() - started_perf) * 1000),
                    error_code=type(exc).__name__[:100],
                )
            )
            return

        if found_candidate:
            outcome = "SucceededWithCandidates"
        elif found_failure:
            outcome = "RecoverableFailure"
        else:
            outcome = "SucceededNoCandidates"
        stage_runs.append(
            StageRun(
                analyzer=analyzer_enum_for(analyzer_id),
                outcome=outcome,
                started_at_utc=started_at,
                elapsed_ms=int((time.perf_counter() - started_perf) * 1000),
                error_code=error_code if outcome == "RecoverableFailure" else None,
            )
        )
