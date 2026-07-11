from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mediatrace_worker.protocol.messages import LeaseDescriptor


class LeaseError(ValueError):
    """Raised when a lease descriptor is invalid, expired or cannot be redeemed."""


class SecretLeaseContent(BaseModel):
    """The redeemed content of a ReadOnce secret lease file.

    ``WorkerExecutionRequestV1`` carries no url, format or header fields of its
    own (see contracts/worker-execution-v1.schema.json) - every piece of
    "what to fetch and how" data a download engine needs travels as a
    purpose-bound secret lease instead, one lease per concern, so the wire
    envelope itself stays free of anything sensitive. A lease's ``purpose``
    (e.g. "direct-url", "page-url", "format-selection", "request-headers")
    tells the redeeming engine which of these optional fields to expect.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str | None = None
    formatKey: str | None = None
    headers: dict[str, str] = Field(default_factory=lambda: dict[str, str]())


def leases_root() -> Path:
    """The ACL-restricted per-user directory the host materializes leases under.

    This worker reads the inherited LOCALAPPDATA environment variable, which the
    host pins (MediaTrace.PythonBridge WorkerSupervisor.BuildStartInfo) to the value
    it resolved via the known-folder API - so both sides agree on this exact path
    byte-for-byte even when the ambient env var and the known-folder API would
    otherwise diverge. This is not platformdirs' app-author nesting (used elsewhere
    for browser-profiles), which is Python-only and not guaranteed to match a
    parallel .NET implementation. See MediaTrace.Security.LeaseManager for the
    host-side counterpart.
    """
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise LeaseError("LOCALAPPDATA is not set in the worker's environment")
    return Path(base) / "MediaTrace" / "leases"


def _require_not_expired(lease: LeaseDescriptor) -> None:
    if datetime.now(UTC) >= lease.expiresAtUtc:
        raise LeaseError(f"lease has expired: {lease.leaseId}")


@dataclass(frozen=True, slots=True)
class JobDirectory:
    path: Path


def resolve_job_directory(lease: LeaseDescriptor) -> JobDirectory:
    """Resolves a WriteJobDirectory lease descriptor to its host-created directory.

    Fails closed: the directory must already exist (the host creates and ACLs it
    before calling download.start) and must resolve to a direct child of
    leases_root() - defense in depth on top of the lease id's own uuid-only
    shape (LeaseDescriptor.leaseId), which already makes path traversal
    impossible via the id string itself.
    """
    if lease.accessMode != "WriteJobDirectory":
        raise LeaseError("expected a WriteJobDirectory lease")
    _require_not_expired(lease)

    root = leases_root().resolve()
    path = (root / lease.leaseId).resolve()
    if path.parent != root:
        raise LeaseError("resolved job directory escapes the lease root")
    if not path.is_dir():
        raise LeaseError(f"job directory lease does not exist: {lease.leaseId}")
    return JobDirectory(path=path)


def redeem_secret(lease: LeaseDescriptor) -> SecretLeaseContent:
    """Reads and deletes a ReadOnce secret lease file, returning its content.

    Deletes the backing file immediately after reading it, regardless of what
    the caller does with the result afterward, so a lease can never be redeemed
    twice even under a caller retry (ADR 0007 / 29-ipc-protocol.md section 8:
    "the worker never echoes lease contents... and revokes/deletes it after use").
    """
    if lease.accessMode != "ReadOnce":
        raise LeaseError("expected a ReadOnce lease")
    _require_not_expired(lease)

    root = leases_root().resolve()
    path = (root / f"{lease.leaseId}.json").resolve()
    if path.parent != root:
        raise LeaseError("resolved secret lease escapes the lease root")

    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise LeaseError(f"secret lease does not exist: {lease.leaseId}") from exc
    finally:
        path.unlink(missing_ok=True)

    try:
        return SecretLeaseContent.model_validate_json(raw)
    except ValidationError as exc:
        raise LeaseError("secret lease content has an invalid shape") from exc


def find_lease(leases: list[LeaseDescriptor], purpose: str) -> LeaseDescriptor:
    """Finds the one secret lease with a given purpose, or fails closed."""
    matches = [lease for lease in leases if lease.purpose == purpose]
    if not matches:
        raise LeaseError(f"no secret lease with purpose {purpose!r} was provided")
    if len(matches) > 1:
        raise LeaseError(f"more than one secret lease with purpose {purpose!r} was provided")
    return matches[0]
