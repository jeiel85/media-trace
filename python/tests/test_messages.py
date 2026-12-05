from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from mediatrace_worker.protocol.messages import (
    ENVELOPE_ADAPTER,
    HOST_ENVELOPE_ADAPTER,
    CancelEnvelope,
    DownloadStartParams,
    EventEnvelope,
    RequestEnvelope,
    ResponseEnvelope,
    WorkerHandshakeV2,
    WorkerInitializeParams,
    negotiate_protocol,
    parse_host_envelope,
)


def test_host_parser_rejects_wrong_direction() -> None:
    with pytest.raises(ValidationError):
        parse_host_envelope(
            {
                "protocol": "1.0",
                "kind": "event",
                "event": "analysis.progress",
                "operationId": "op-1",
                "sequence": 1,
                "payload": {},
            }
        )


def test_initialize_range_and_negotiation() -> None:
    params = WorkerInitializeParams(
        supportedProtocolMin="1.0", supportedProtocolMax="1.0", hostVersion="0.1.0", locale="ko-KR"
    )
    assert params.supportedProtocolMin == "1.0" and negotiate_protocol("1.0", "1.0") == "1.0"
    assert negotiate_protocol("2.0", "2.1") is None


def test_response_requires_exactly_one_payload() -> None:
    with pytest.raises(ValidationError):
        ResponseEnvelope(id="req-1")
    with pytest.raises(ValidationError):
        ResponseEnvelope(id="req-1", result={}, error={"code": "x"})


def test_handshake_v2_round_trip() -> None:
    handshake = WorkerHandshakeV2(
        selectedProtocol="1.0",
        workerVersion="0.1.0",
        pythonVersion="3.13.0",
        packageMetadataSha256="a" * 64,
        capabilities=["extract.yt_dlp", "download.httpx"],
        adapters=["yt-dlp"],
        tools=[{"name": "ffmpeg", "healthy": True}],
    )
    data = handshake.model_dump(mode="json")
    assert data["schemaVersion"] == 2
    assert data["selectedProtocol"] == "1.0"
    assert data["capabilities"] == ["extract.yt_dlp", "download.httpx"]
    restored = WorkerHandshakeV2.model_validate(data)
    assert restored == handshake


def test_handshake_v2_rejects_bad_hash() -> None:
    with pytest.raises(ValidationError):
        WorkerHandshakeV2(
            selectedProtocol="1.0",
            workerVersion="v",
            pythonVersion="3.13",
            packageMetadataSha256="not-hex",
            capabilities=[],
            adapters=[],
            tools=[],
        )


def test_request_envelope_serialization_round_trip() -> None:
    request = RequestEnvelope(
        protocol="1.0",
        kind="request",
        id="req-01J00000000000000000000000",
        method="analysis.start",
        operationId="op-01J00000000000000000000000",
        params={"url": "https://example.com"},
    )
    data = request.model_dump(mode="json")
    assert data["kind"] == "request"
    restored = RequestEnvelope.model_validate(data)
    assert restored.method == "analysis.start"
    assert restored.params == {"url": "https://example.com"}


def test_cancel_envelope_serialization() -> None:
    cancel = CancelEnvelope(protocol="1.0", operationId="op-1", reason="user abort")
    data = cancel.model_dump(mode="json")
    assert data["kind"] == "cancel"
    assert data["reason"] == "user abort"
    restored = CancelEnvelope.model_validate(data)
    assert restored.operationId == "op-1"


def test_event_envelope_serialization() -> None:
    event = EventEnvelope(
        event="analysis.progress",
        operationId="op-1",
        sequence=5,
        payload={"percent": 42},
    )
    data = event.model_dump(mode="json")
    assert data["sequence"] == 5
    restored = EventEnvelope.model_validate(data)
    assert restored.event == "analysis.progress"


def test_full_envelope_adapter_discriminated_union() -> None:
    envelopes: list[dict[str, object]] = [
        {"protocol": "1.0", "kind": "request", "id": "r1", "method": "worker.health", "params": {}},
        {"protocol": "1.0", "kind": "response", "id": "r2", "result": {"ok": True}},
        {
            "protocol": "1.0",
            "kind": "event",
            "event": "test.evt",
            "operationId": "op-1",
            "sequence": 0,
            "payload": {},
        },
        {"protocol": "1.0", "kind": "cancel", "operationId": "op-1"},
    ]
    for raw in envelopes:
        parsed = ENVELOPE_ADAPTER.validate_python(raw)
        assert parsed.kind == raw["kind"]


def test_host_envelope_adapter_rejects_response_and_event() -> None:
    with pytest.raises(ValidationError):
        HOST_ENVELOPE_ADAPTER.validate_python(
            {"protocol": "1.0", "kind": "response", "id": "x", "result": {}}
        )
    with pytest.raises(ValidationError):
        HOST_ENVELOPE_ADAPTER.validate_python(
            {
                "protocol": "1.0",
                "kind": "event",
                "event": "x.y",
                "operationId": "op-1",
                "sequence": 0,
                "payload": {},
            }
        )


def test_request_rejects_invalid_method_pattern() -> None:
    with pytest.raises(ValidationError):
        RequestEnvelope(protocol="1.0", kind="request", id="r1", method="Invalid")


def test_request_rejects_invalid_id_pattern() -> None:
    with pytest.raises(ValidationError):
        RequestEnvelope(protocol="1.0", kind="request", id="has spaces", method="worker.health")


def test_cancel_requires_valid_operation_id() -> None:
    with pytest.raises(ValidationError):
        CancelEnvelope(protocol="1.0", operationId="")
    cancel = CancelEnvelope(protocol="1.0", operationId="op-valid")
    assert re.match(r"^[A-Za-z0-9]", cancel.operationId)


def test_worker_initialize_params_rejects_reversed_range() -> None:
    with pytest.raises(ValidationError):
        WorkerInitializeParams(
            supportedProtocolMin="1.2",
            supportedProtocolMax="1.0",
            hostVersion="h",
            locale="en",
        )


def test_response_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ResponseEnvelope(protocol="1.0", id="r1", result={}, error=None, sneaky=True)  # type: ignore[call-arg]


def _download_start_params(temporary_relative_file_name: str) -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "operationId": "dl-1",
        "planId": "00000000-0000-4000-8000-000000000001",
        "engine": "Httpx",
        "jobDirectoryLease": {
            "leaseId": "00000000-0000-4000-8000-000000000002",
            "purpose": "job-directory",
            "expiresAtUtc": "2099-01-01T00:00:00Z",
            "accessMode": "WriteJobDirectory",
            "expectedContentType": "application/octet-stream",
        },
        "temporaryRelativeFileName": temporary_relative_file_name,
        "secretLeases": [],
        "limits": {"timeoutSeconds": 30, "stdoutBytes": 8192, "stderrBytes": 8192},
    }


@pytest.mark.parametrize("name", ["output.part", "sub/output.part", r"sub\output.part"])
def test_download_start_accepts_relative_temporary_file_name(name: str) -> None:
    params = DownloadStartParams.model_validate(_download_start_params(name))
    assert params.temporaryRelativeFileName == name


@pytest.mark.parametrize(
    "name",
    [
        r"\Windows\output.part",
        "/etc/output.part",
        r"\\server\share\output.part",
        "//server/share/output.part",
    ],
)
def test_download_start_rejects_rooted_temporary_file_name(name: str) -> None:
    # A rooted name makes job_directory / name resolve outside the job directory
    # (pathlib drops the left operand's directory on Windows), which would let an
    # engine write or delete a file anywhere on the drive.
    with pytest.raises(ValidationError, match="relative to the job directory"):
        DownloadStartParams.model_validate(_download_start_params(name))
