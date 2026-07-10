from __future__ import annotations

import json

import pytest

from mediatrace_worker.protocol.diagnostics import write_stderr


def test_write_stderr_emits_json_line(capsys: pytest.CaptureFixture[str]) -> None:
    write_stderr("worker.test", key="value")
    captured = capsys.readouterr()
    lines = captured.err.strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["event"] == "worker.test"
    assert entry["key"] == "value"
    assert "ts" in entry


def test_write_stderr_flushes() -> None:
    write_stderr("flush.test")


def test_write_stderr_handles_non_string_fields(capsys: pytest.CaptureFixture[str]) -> None:
    write_stderr("numeric", count=42, flag=True, nested={"a": 1})
    captured = capsys.readouterr()
    entry = json.loads(captured.err.strip())
    assert entry["count"] == 42
    assert entry["flag"] is True
    assert entry["nested"] == {"a": 1}
