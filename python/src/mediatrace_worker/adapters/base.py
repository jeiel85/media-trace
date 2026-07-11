from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from mediatrace_worker.analyzers.contracts import AnalyzerContext, AnalyzerEvidence


class MediaCandidate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sourceUrl: HttpUrl
    manifestUrl: HttpUrl | None = None
    mediaType: str
    engine: str
    quality: str | None = None
    width: int | None = None
    height: int | None = None
    codec: str | None = None
    bandwidth: int | None = None
    language: str | None = None
    formatId: str | None = None
    extractorKey: str | None = None
    protected: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class AdapterError(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    engine: str
    errorType: str
    message: str
    recoverable: bool = True


class BaseAnalyzerAdapter(ABC):
    adapter_id: str
    host_patterns: tuple[str, ...]
    _capabilities: frozenset[str]

    def __init__(self) -> None:
        self._capabilities = frozenset()

    @property
    def id(self) -> str:
        return self.adapter_id

    @property
    def priority(self) -> int:
        return 0

    @abstractmethod
    def analyze(
        self,
        context: AnalyzerContext,
    ) -> AsyncIterator[AnalyzerEvidence]: ...

    def get_capabilities(self) -> frozenset[str]:
        return self._capabilities

    def normalize_error(self, exc: BaseException) -> AdapterError:
        return AdapterError(
            engine=self.adapter_id,
            errorType=type(exc).__name__,
            message=str(exc)[:500],
            recoverable=True,
        )

    def candidate_to_evidence(self, candidate: MediaCandidate) -> AnalyzerEvidence:
        return AnalyzerEvidence(
            engine=self.adapter_id,
            kind="candidate",
            safeUrl=str(candidate.sourceUrl),
            fields=candidate.model_dump(mode="json"),
        )

    def error_to_evidence(self, error: AdapterError) -> AnalyzerEvidence:
        return AnalyzerEvidence(
            engine=self.adapter_id,
            kind="engine.failure",
            fields=error.model_dump(mode="json"),
        )
