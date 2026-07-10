from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from pydantic import HttpUrl, TypeAdapter, ValidationError

from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.analyzers.pipeline import AnalyzerPipeline


class GoodAnalyzer:
    id = "good"

    async def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        yield AnalyzerEvidence(
            engine=self.id,
            kind="candidate",
            safeUrl=str(context.pageUrl),
            fields={"operationId": context.operationId},
        )


class FailingAnalyzer:
    id = "bad"

    async def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]:
        _ = context
        raise RuntimeError("secret failure detail")
        yield AnalyzerEvidence(engine=self.id, kind="unreachable")


@pytest.mark.asyncio
async def test_analyzer_pipeline_yields_evidence_and_redacted_failure_shape() -> None:
    context = AnalyzerContext(
        operationId="op", pageUrl=TypeAdapter(HttpUrl).validate_python("https://example.com/video")
    )
    pipeline = AnalyzerPipeline(analyzers=[GoodAnalyzer(), FailingAnalyzer()])
    evidence = [item async for item in pipeline.run(context)]
    assert evidence[0].engine == "good" and evidence[0].kind == "candidate"
    assert evidence[1].engine == "bad" and evidence[1].kind == "engine.failure"
    assert evidence[1].fields == {"exceptionType": "RuntimeError"}


def test_analyzer_contracts_are_strict() -> None:
    context = AnalyzerContext(
        operationId="op",
        pageUrl=TypeAdapter(HttpUrl).validate_python("https://example.com"),
        forceBrowser=True,
        limits={"maxHtmlBytes": 1024},
    )
    assert context.forceBrowser is True
    with pytest.raises(ValidationError):
        AnalyzerEvidence(engine="x", kind="y", unexpected=True)  # type: ignore[call-arg]
