from __future__ import annotations

import pytest
from pydantic import ValidationError

from mediatrace_worker.protocol.messages import (
    ResponseEnvelope,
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
