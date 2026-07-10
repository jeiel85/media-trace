from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from mediatrace_worker.analyzers.contracts import Analyzer, AnalyzerContext, AnalyzerEvidence


@dataclass(slots=True, frozen=True)
class AnalyzerPipeline:
    analyzers: Sequence[Analyzer]

    async def run(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        for analyzer in self.analyzers:
            try:
                async for evidence in analyzer.analyze(context):
                    yield evidence
            except Exception as exc:
                # The production implementation maps component-specific exceptions into
                # typed, redacted failure evidence and applies the fallback policy.
                yield AnalyzerEvidence(
                    engine=analyzer.id,
                    kind="engine.failure",
                    fields={"exceptionType": type(exc).__name__},
                )
