from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from mediatrace_worker.core.leases import (
    LeaseError,
    find_lease,
    redeem_secret,
    resolve_job_directory,
)
from mediatrace_worker.protocol.messages import LeaseDescriptor


@pytest.fixture(autouse=True)
def _lease_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path / "MediaTrace" / "leases"
    root.mkdir(parents=True)
    return root


def _lease(
    *,
    access_mode: str = "WriteJobDirectory",
    expires_in: timedelta = timedelta(minutes=5),
    lease_id: str | None = None,
    purpose: str = "test",
) -> LeaseDescriptor:
    return LeaseDescriptor(
        leaseId=lease_id or str(uuid.uuid4()),
        purpose=purpose,
        expiresAtUtc=datetime.now(UTC) + expires_in,
        accessMode=access_mode,  # type: ignore[arg-type]
        expectedContentType="application/octet-stream",
    )


def test_resolve_job_directory_happy_path(_lease_root: Path) -> None:
    lease = _lease()
    (_lease_root / lease.leaseId).mkdir()

    job_dir = resolve_job_directory(lease)

    assert job_dir.path == (_lease_root / lease.leaseId).resolve()


def test_resolve_job_directory_missing_directory_fails_closed(_lease_root: Path) -> None:
    lease = _lease()

    with pytest.raises(LeaseError, match="does not exist"):
        resolve_job_directory(lease)


def test_resolve_job_directory_wrong_access_mode_rejected(_lease_root: Path) -> None:
    lease = _lease(access_mode="ReadOnce")
    (_lease_root / lease.leaseId).mkdir()

    with pytest.raises(LeaseError, match="WriteJobDirectory"):
        resolve_job_directory(lease)


def test_resolve_job_directory_expired_lease_rejected(_lease_root: Path) -> None:
    lease = _lease(expires_in=timedelta(seconds=-1))
    (_lease_root / lease.leaseId).mkdir()

    with pytest.raises(LeaseError, match="expired"):
        resolve_job_directory(lease)


def test_redeem_secret_happy_path_reads_and_deletes(_lease_root: Path) -> None:
    lease = _lease(access_mode="ReadOnce")
    path = _lease_root / f"{lease.leaseId}.json"
    path.write_text(json.dumps({"headers": {"Cookie": "session=abc"}}), encoding="utf-8")

    content = redeem_secret(lease)

    assert content.headers == {"Cookie": "session=abc"}
    assert content.url is None
    assert not path.exists()


def test_redeem_secret_url_and_format_key(_lease_root: Path) -> None:
    lease = _lease(access_mode="ReadOnce")
    path = _lease_root / f"{lease.leaseId}.json"
    path.write_text(
        json.dumps({"url": "https://cdn.example.com/a.mp4", "formatKey": "137+140"}),
        encoding="utf-8",
    )

    content = redeem_secret(lease)

    assert content.url == "https://cdn.example.com/a.mp4"
    assert content.formatKey == "137+140"
    assert content.headers == {}


def test_redeem_secret_second_read_fails_closed(_lease_root: Path) -> None:
    lease = _lease(access_mode="ReadOnce")
    path = _lease_root / f"{lease.leaseId}.json"
    path.write_text(json.dumps({"headers": {}}), encoding="utf-8")

    redeem_secret(lease)

    with pytest.raises(LeaseError, match="does not exist"):
        redeem_secret(lease)


def test_redeem_secret_wrong_access_mode_rejected(_lease_root: Path) -> None:
    lease = _lease(access_mode="WriteJobDirectory")

    with pytest.raises(LeaseError, match="ReadOnce"):
        redeem_secret(lease)


def test_redeem_secret_expired_lease_rejected(_lease_root: Path) -> None:
    lease = _lease(access_mode="ReadOnce", expires_in=timedelta(seconds=-1))
    path = _lease_root / f"{lease.leaseId}.json"
    path.write_text(json.dumps({"headers": {}}), encoding="utf-8")

    with pytest.raises(LeaseError, match="expired"):
        redeem_secret(lease)


def test_redeem_secret_invalid_shape_rejected(_lease_root: Path) -> None:
    lease = _lease(access_mode="ReadOnce")
    path = _lease_root / f"{lease.leaseId}.json"
    path.write_text(json.dumps({"headers": "not-a-dict"}), encoding="utf-8")

    with pytest.raises(LeaseError, match="invalid shape"):
        redeem_secret(lease)


def test_find_lease_returns_matching_purpose() -> None:
    direct = _lease(access_mode="ReadOnce", purpose="direct-url")
    headers = _lease(access_mode="ReadOnce", purpose="request-headers")

    found = find_lease([direct, headers], "direct-url")

    assert found is direct


def test_find_lease_missing_purpose_raises() -> None:
    with pytest.raises(LeaseError, match="no secret lease"):
        find_lease([], "direct-url")


def test_find_lease_duplicate_purpose_raises() -> None:
    first = _lease(access_mode="ReadOnce", purpose="direct-url")
    second = _lease(access_mode="ReadOnce", purpose="direct-url")

    with pytest.raises(LeaseError, match="more than one"):
        find_lease([first, second], "direct-url")


def test_leases_root_missing_env_var_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    from mediatrace_worker.core.leases import leases_root

    with pytest.raises(LeaseError, match="LOCALAPPDATA"):
        leases_root()
