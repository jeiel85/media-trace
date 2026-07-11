from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.server import ProtocolServer


def _frame(value: dict[str, object]) -> bytes:
    payload = json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload


def _request(
    request_id: str, method: str, *, params: dict[str, object] | None = None
) -> dict[str, object]:
    return {
        "protocol": "1.0",
        "kind": "request",
        "id": request_id,
        "method": method,
        "params": params or {},
    }


def _initialize() -> dict[str, object]:
    return _request(
        "init",
        "worker.initialize",
        params={
            "supportedProtocolMin": "1.0",
            "supportedProtocolMax": "1.0",
            "hostVersion": "test-host",
            "locale": "ko-KR",
        },
    )


async def _run_server(messages: list[dict[str, object]]) -> list[dict[str, Any]]:
    source = BytesIO(b"".join(_frame(message) for message in messages))
    target = BytesIO()
    await ProtocolServer(reader=FrameReader(source), writer=FrameWriter(target)).run()
    target.seek(0)
    reader = FrameReader(target)
    responses: list[dict[str, Any]] = []
    while (response := await reader.read()) is not None:
        responses.append(response)
    return responses


def _by_id(responses: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): item for item in responses}


def _valid_rule_payload(rule_id: str) -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "id": rule_id,
        "version": "1.0.0",
        "priority": 5,
        "hostPatterns": ["example.com"],
        "enabled": True,
    }


@pytest.mark.asyncio
async def test_rules_reload_reports_valid_and_invalid_rules(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    rules_dir = tmp_path / "MediaTrace" / "Rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / "valid.json").write_text(
        json.dumps(_valid_rule_payload("valid-rule")), encoding="utf-8"
    )
    (rules_dir / "broken.json").write_text("{not valid json", encoding="utf-8")

    responses = await _run_server(
        [_initialize(), _request("reload", "rules.reload"), _request("stop", "worker.shutdown")]
    )
    by_id = _by_id(responses)
    rules = by_id["reload"]["result"]["rules"]
    assert len(rules) == 2

    by_source_name = {Path(item["sourcePath"]).name: item for item in rules}

    valid_entry = by_source_name["valid.json"]
    assert valid_entry["id"] == "valid-rule"
    assert valid_entry["version"] == "1.0.0"
    assert valid_entry["priority"] == 5
    assert valid_entry["hostPatterns"] == ["example.com"]
    assert valid_entry["enabled"] is True
    assert valid_entry["validationError"] is None

    broken_entry = by_source_name["broken.json"]
    assert broken_entry["id"] == "broken"
    assert broken_entry["version"] == "0.0.0"
    assert broken_entry["priority"] == 0
    assert broken_entry["hostPatterns"] == []
    assert broken_entry["enabled"] is False
    assert broken_entry["validationError"] is not None


@pytest.mark.asyncio
async def test_rules_reload_with_no_rules_directory_returns_empty_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    responses = await _run_server(
        [_initialize(), _request("reload", "rules.reload"), _request("stop", "worker.shutdown")]
    )
    by_id = _by_id(responses)
    assert by_id["reload"]["result"]["rules"] == []
