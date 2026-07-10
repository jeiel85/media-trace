from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class AnalyzerContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    operationId: str
    pageUrl: HttpUrl
    forceBrowser: bool = False
    secretLeaseId: str | None = None
    limits: dict[str, int] = Field(default_factory=dict)


class AnalyzerEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    engine: str
    kind: str
    safeUrl: str | None = None
    fields: dict[str, Any] = Field(default_factory=dict)


class Analyzer(Protocol):
    @property
    def id(self) -> str: ...

    def analyze(self, context: AnalyzerContext) -> AsyncIterator[AnalyzerEvidence]: ...
