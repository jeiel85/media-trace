from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

PROTOCOL_MIN = "1.0"
PROTOCOL_MAX = "1.0"
PROTOCOL_VERSION = PROTOCOL_MAX
_IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
_METHOD_PATTERN = r"^[a-z][a-z0-9]*(?:\.[A-Za-z][A-Za-z0-9]*)+$"
_UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
_TEMP_FILENAME_FORBIDDEN_PATTERN = r"(^|[\\/])\.\.([\\/]|$)|[:*?\"<>|]"
_MAX_DEPTH = 12
_MAX_COLLECTION_ITEMS = 1_000
_MAX_STRING_CHARS = 65_536


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _validate_shape(value: Any, *, depth: int = 0) -> None:
    if depth > _MAX_DEPTH:
        raise ValueError("JSON nesting exceeds limit")
    if isinstance(value, str):
        if len(value) > _MAX_STRING_CHARS:
            raise ValueError("string exceeds limit")
        return
    if isinstance(value, Mapping):
        mapping = cast(Mapping[object, object], value)
        if len(mapping) > _MAX_COLLECTION_ITEMS:
            raise ValueError("object exceeds item limit")
        for key, item in mapping.items():
            if not isinstance(key, str) or len(key) > 256:
                raise ValueError("invalid object key")
            _validate_shape(item, depth=depth + 1)
    elif isinstance(value, list):
        items = cast(list[object], value)
        if len(items) > _MAX_COLLECTION_ITEMS:
            raise ValueError("array exceeds item limit")
        for item in items:
            _validate_shape(item, depth=depth + 1)


class WorkerInitializeParams(StrictModel):
    supportedProtocolMin: str = Field(pattern=r"^1\.\d+$")
    supportedProtocolMax: str = Field(pattern=r"^1\.\d+$")
    hostVersion: str = Field(min_length=1, max_length=100)
    locale: str = Field(min_length=2, max_length=35)

    @model_validator(mode="after")
    def ordered_range(self) -> WorkerInitializeParams:
        if _version_tuple(self.supportedProtocolMin) > _version_tuple(self.supportedProtocolMax):
            raise ValueError("supported protocol range is reversed")
        return self


class AnalysisStartParams(StrictModel):
    operationId: str = Field(pattern=_IDENTIFIER_PATTERN)
    pageUrl: str = Field(min_length=1, max_length=8192)
    forceBrowser: bool = False
    secretLeaseId: str | None = Field(default=None, pattern=_IDENTIFIER_PATTERN)


class BrowserOpenParams(StrictModel):
    operationId: str = Field(pattern=_IDENTIFIER_PATTERN)
    pageUrl: str = Field(min_length=1, max_length=8192)
    headed: bool = False
    profileId: str | None = Field(default=None, pattern=_IDENTIFIER_PATTERN)


class BrowserOperationParams(StrictModel):
    operationId: str = Field(pattern=_IDENTIFIER_PATTERN)


class LeaseDescriptor(StrictModel):
    leaseId: str = Field(pattern=_UUID_PATTERN)
    purpose: str = Field(min_length=1, max_length=100)
    expiresAtUtc: datetime
    accessMode: Literal["ReadOnce", "WriteJobDirectory"]
    expectedContentType: str = Field(min_length=1, max_length=100)


class DownloadExecutionLimits(StrictModel):
    timeoutSeconds: int = Field(ge=1, le=86400)
    stdoutBytes: int = Field(ge=1024, le=33_554_432)
    stderrBytes: int = Field(ge=1024, le=33_554_432)


class DownloadStartParams(StrictModel):
    schemaVersion: Literal[1] = 1
    operationId: str = Field(pattern=_IDENTIFIER_PATTERN)
    planId: str = Field(pattern=_UUID_PATTERN)
    engine: Literal["Httpx", "YtDlp", "Streamlink", "Ffmpeg"]
    jobDirectoryLease: LeaseDescriptor
    temporaryRelativeFileName: str = Field(min_length=1, max_length=240)
    secretLeases: list[LeaseDescriptor] = Field(
        default_factory=lambda: list[LeaseDescriptor](), max_length=8
    )
    limits: DownloadExecutionLimits

    @model_validator(mode="after")
    def job_directory_lease_is_write_mode(self) -> DownloadStartParams:
        if self.jobDirectoryLease.accessMode != "WriteJobDirectory":
            raise ValueError("jobDirectoryLease must use WriteJobDirectory access mode")
        if any(lease.accessMode != "ReadOnce" for lease in self.secretLeases):
            raise ValueError("secretLeases entries must use ReadOnce access mode")
        if re.search(_TEMP_FILENAME_FORBIDDEN_PATTERN, self.temporaryRelativeFileName):
            raise ValueError("temporaryRelativeFileName contains forbidden characters")
        # The forbidden-character pattern above blocks ".." segments and drive letters
        # (":"), but not a rooted name: on Windows, job_directory / "\Windows\x" (or
        # "/x", or a "\\server\share" UNC prefix) discards the job directory and
        # resolves against the drive root, so the engine would write - or, for an
        # existing file without resume metadata, delete - a file outside the job lease.
        name = self.temporaryRelativeFileName
        if PureWindowsPath(name).anchor or PurePosixPath(name).is_absolute():
            raise ValueError("temporaryRelativeFileName must be relative to the job directory")
        return self


class RequestEnvelope(StrictModel):
    protocol: str = Field(pattern=r"^1\.\d+$")
    kind: Literal["request"]
    id: str = Field(pattern=_IDENTIFIER_PATTERN)
    method: str = Field(pattern=_METHOD_PATTERN)
    operationId: str | None = Field(default=None, pattern=_IDENTIFIER_PATTERN)
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def bounded_params(self) -> RequestEnvelope:
        _validate_shape(self.params)
        return self


class ResponseEnvelope(StrictModel):
    protocol: str = Field(default=PROTOCOL_VERSION, pattern=r"^1\.\d+$")
    kind: Literal["response"] = "response"
    id: str = Field(pattern=_IDENTIFIER_PATTERN)
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None

    @model_validator(mode="after")
    def exactly_one_payload(self) -> ResponseEnvelope:
        if (self.result is None) == (self.error is None):
            raise ValueError("exactly one of result or error is required")
        _validate_shape(self.result if self.result is not None else self.error)
        return self


class EventEnvelope(StrictModel):
    protocol: str = Field(default=PROTOCOL_VERSION, pattern=r"^1\.\d+$")
    kind: Literal["event"] = "event"
    event: str = Field(pattern=_METHOD_PATTERN)
    operationId: str = Field(pattern=_IDENTIFIER_PATTERN)
    sequence: int = Field(ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def bounded_payload(self) -> EventEnvelope:
        _validate_shape(self.payload)
        return self


class CancelEnvelope(StrictModel):
    protocol: str = Field(default=PROTOCOL_VERSION, pattern=r"^1\.\d+$")
    kind: Literal["cancel"] = "cancel"
    operationId: str = Field(pattern=_IDENTIFIER_PATTERN)
    reason: str | None = Field(default=None, max_length=200)


Envelope = Annotated[
    RequestEnvelope | ResponseEnvelope | EventEnvelope | CancelEnvelope, Field(discriminator="kind")
]
HostEnvelope = Annotated[RequestEnvelope | CancelEnvelope, Field(discriminator="kind")]
ENVELOPE_ADAPTER: TypeAdapter[Envelope] = TypeAdapter(Envelope)
HOST_ENVELOPE_ADAPTER: TypeAdapter[HostEnvelope] = TypeAdapter(HostEnvelope)


class WorkerHandshakeV2(StrictModel):
    schemaVersion: Literal[2] = 2
    selectedProtocol: str = Field(pattern=r"^1\.\d+$")
    workerVersion: str = Field(min_length=1, max_length=100)
    pythonVersion: str = Field(min_length=1, max_length=100)
    packageMetadataSha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    capabilities: list[str] = Field(default_factory=list, max_length=100)
    adapters: list[str] = Field(default_factory=list, max_length=100)
    tools: list[Any] = Field(default_factory=list, max_length=20)


def _version_tuple(value: str) -> tuple[int, int]:
    major, minor = value.split(".", 1)
    return int(major), int(minor)


def negotiate_protocol(minimum: str, maximum: str) -> str | None:
    low = max(_version_tuple(minimum), _version_tuple(PROTOCOL_MIN))
    high = min(_version_tuple(maximum), _version_tuple(PROTOCOL_MAX))
    return f"{high[0]}.{high[1]}" if low <= high else None


def parse_envelope(value: object) -> Envelope:
    return ENVELOPE_ADAPTER.validate_python(value)


def parse_host_envelope(value: object) -> HostEnvelope:
    return HOST_ENVELOPE_ADAPTER.validate_python(value)
