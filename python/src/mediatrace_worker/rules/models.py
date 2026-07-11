"""Pydantic models for a declarative site rule (contracts/site-rule.schema.json).

Field names, types and bounds mirror the JSON Schema exactly - it is the
canonical contract shared with the C# host's ``MediaTrace.Contracts.SiteRuleV1``
(``src/MediaTrace.Contracts/SiteRuleV1.cs``). Field names are the schema's
camelCase keys directly (matching this codebase's established convention in
``protocol/messages.py`` - no alias generator).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

_ID_PATTERN = r"^[a-z0-9][a-z0-9.-]{2,80}$"
_VERSION_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?$"

ScoreAdjustmentMatchType = Literal["Host", "Path", "ContentType"]
ExtractionTargetField = Literal["SourceUrl", "ManifestUrl"]


class ScoreAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    matchType: ScoreAdjustmentMatchType
    pattern: str = Field(max_length=500)
    weight: int = Field(ge=-100, le=100)


class CssExtractionRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    selector: str = Field(min_length=1, max_length=500)
    attribute: str = Field(min_length=1, max_length=100)
    targetField: ExtractionTargetField


class JmesPathExtractionRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    expression: str = Field(min_length=1, max_length=1024)
    targetField: ExtractionTargetField


class SiteRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schemaVersion: Literal[1]
    id: str = Field(pattern=_ID_PATTERN)
    version: str = Field(pattern=_VERSION_PATTERN)
    priority: int = Field(ge=-1000, le=1000)
    hostPatterns: list[Annotated[str, Field(max_length=255)]] = Field(
        min_length=1, max_length=100
    )
    enabled: bool
    pageUrlPatterns: list[Annotated[str, Field(max_length=1000)]] | None = Field(
        default=None, max_length=100
    )
    iframeSelectors: list[Annotated[str, Field(max_length=500)]] | None = Field(
        default=None, max_length=100
    )
    playButtonSelectors: list[Annotated[str, Field(max_length=500)]] | None = Field(
        default=None, max_length=100
    )
    waitForSelectors: list[Annotated[str, Field(max_length=500)]] | None = Field(
        default=None, max_length=100
    )
    mediaHostHints: list[Annotated[str, Field(max_length=255)]] | None = Field(
        default=None, max_length=100
    )
    negativeHostHints: list[Annotated[str, Field(max_length=255)]] | None = Field(
        default=None, max_length=100
    )
    jsonKeyHints: list[Annotated[str, Field(max_length=100)]] | None = Field(
        default=None, max_length=100
    )
    scoreAdjustments: list[ScoreAdjustment] | None = Field(default=None, max_length=100)
    protectionMarkers: list[Annotated[str, Field(max_length=500)]] | None = Field(
        default=None, max_length=100
    )
    cssExtractionRules: list[CssExtractionRule] | None = Field(default=None, max_length=20)
    jmesPathExtractionRules: list[JmesPathExtractionRule] | None = Field(
        default=None, max_length=20
    )
