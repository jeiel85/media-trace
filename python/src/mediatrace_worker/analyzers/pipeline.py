from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from mediatrace_worker.adapters.base import BaseAnalyzerAdapter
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
                # Adapters that know how to redact/classify their own exceptions do so;
                # any other analyzer falls back to a generic typed failure so one
                # engine's crash never aborts the remaining engines in the chain.
                if isinstance(analyzer, BaseAnalyzerAdapter):
                    yield analyzer.error_to_evidence(analyzer.normalize_error(exc))
                else:
                    yield AnalyzerEvidence(
                        engine=analyzer.id,
                        kind="engine.failure",
                        fields={"exceptionType": type(exc).__name__},
                    )
