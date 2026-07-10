from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class WorkerLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    maxFrameBytes: int = Field(default=8 * 1024 * 1024, ge=64 * 1024, le=64 * 1024 * 1024)
    maxHtmlBytes: int = Field(default=16 * 1024 * 1024, ge=1, le=64 * 1024 * 1024)
    maxJsonBytes: int = Field(default=32 * 1024 * 1024, ge=1, le=128 * 1024 * 1024)
    maxManifestBytes: int = Field(default=8 * 1024 * 1024, ge=1, le=32 * 1024 * 1024)
    maxRedirects: int = Field(default=10, ge=0, le=30)
    maxCandidates: int = Field(default=500, ge=1, le=5000)
    operationTimeoutSeconds: int = Field(default=300, ge=5, le=3600)
    browserIdleTimeoutSeconds: int = Field(default=120, ge=10, le=1800)
