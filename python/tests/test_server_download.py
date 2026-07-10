from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.downloaders.base import (
    BaseDownloadEngine,
    DownloadContext,
    DownloadEngineError,
)
from mediatrace_worker.downloaders.ffprobe_validate import FfprobeSummary
from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.messages import DownloadStartParams, RequestEnvelope
from mediatrace_worker.protocol.server import ProtocolServer

pytestmark = pytest.mark.asyncio()


@pytest.fixture(autouse=True)
def _lease_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path / "MediaTrace" / "leases"
    root.mkdir(parents=True)
    return root


async def _initialized_server() -> tuple[ProtocolServer, BytesIO]:
    output = BytesIO()
    server = ProtocolServer(reader=FrameReader(BytesIO(b"")), writer=FrameWriter(output))
    init_request = RequestEnvelope(
        protocol="1.0",
        kind="request",
        id="init",
        method="worker.initialize",
        params={
            "supportedProtocolMin": "1.0",
            "supportedProtocolMax": "1.0",
            "hostVersion": "test-host",
            "locale": "ko-KR",
        },
    )
    await server._initialize(init_request)  # pyright: ignore[reportPrivateUsage]
    return server, output


async def _read_all_frames(buffer: BytesIO) -> list[dict[str, Any]]:
    buffer.seek(0)
    reader = FrameReader(buffer)
    frames: list[dict[str, Any]] = []
    while (frame := await reader.read()) is not None:
        frames.append(frame)
    return frames


def _make_job_directory(root: Path) -> dict[str, Any]:
    lease_id = str(uuid4())
    (root / lease_id).mkdir()
    return {
        "leaseId": lease_id,
        "purpose": "job-output",
        "expiresAtUtc": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
        "accessMode": "WriteJobDirectory",
        "expectedContentType": "application/vnd.mediatrace.directory-lease",
    }


def _make_secret_lease(root: Path, *, purpose: str, content: dict[str, Any]) -> dict[str, Any]:
    lease_id = str(uuid4())
    (root / f"{lease_id}.json").write_text(json.dumps(content), encoding="utf-8")
    return {
        "leaseId": lease_id,
        "purpose": purpose,
        "expiresAtUtc": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
        "accessMode": "ReadOnce",
        "expectedContentType": "application/json",
    }


def _download_params(
    root: Path,
    *,
    engine: str = "Httpx",
    extra_leases: list[dict[str, Any]] | None = None,
    source_url: str = "https://cdn.example.com/fixture.mp4?token=super-secret-value",
) -> dict[str, Any]:
    operation_id = f"dl-{uuid4()}"
    job_lease = _make_job_directory(root)
    secret_leases = [
        _make_secret_lease(
            root,
            purpose="page-url" if engine in ("YtDlp", "Streamlink") else "direct-url",
            content={"url": source_url},
        )
    ]
    if extra_leases:
        secret_leases.extend(extra_leases)
    return {
        "schemaVersion": 1,
        "operationId": operation_id,
        "planId": str(uuid4()),
        "engine": engine,
        "jobDirectoryLease": job_lease,
        "temporaryRelativeFileName": "output.part",
        "secretLeases": secret_leases,
        "limits": {"timeoutSeconds": 30, "stdoutBytes": 8192, "stderrBytes": 8192},
    }


class _FakeEngine(BaseDownloadEngine):
    engine_id = "Httpx"

    def __init__(
        self,
        *,
        write_bytes: bytes = b"fixture-media-bytes",
        error: Exception | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self._write_bytes = write_bytes
        self._error = error
        self._extra = extra

    async def execute(self, context: DownloadContext) -> AsyncIterator[AnalyzerEvidence]:
        yield self.progress_evidence(bytes_downloaded=1, total_bytes=len(self._write_bytes))
        if self._error is not None:
            raise self._error
        context.output_path.write_bytes(self._write_bytes)
        yield self.completed_evidence(size_bytes=len(self._write_bytes), extra=self._extra)


def _select_stub(engine: BaseDownloadEngine) -> Any:
    """A _select_download_engine replacement (sync, matching the real method's
    signature) that always returns the same pre-built fake engine regardless of
    the requested engine kind/context."""

    def _select(
        self: ProtocolServer, engine_name: str, context: DownloadContext
    ) -> BaseDownloadEngine:
        return engine

    return _select


def _terminal_event(frames: list[dict[str, Any]]) -> dict[str, Any]:
    events = [f for f in frames if f.get("kind") == "event"]
    terminal = [
        e
        for e in events
        if e["event"].startswith("download.") and e["event"] != "download.evidence"
    ]
    got = [e["event"] for e in terminal]
    assert len(terminal) == 1, f"expected exactly one terminal event, got {got}"
    return terminal[0]


class TestRunDownloadHappyPath:
    async def test_streams_evidence_and_completes_with_ffprobe_summary(
        self, monkeypatch: pytest.MonkeyPatch, _lease_root: Path
    ) -> None:
        server, output = await _initialized_server()
        params_dict = _download_params(_lease_root, engine="Httpx")

        async def _fake_validate(path: Path, *, timeout_seconds: float) -> FfprobeSummary:
            assert path.read_bytes() == b"fixture-media-bytes"
            return FfprobeSummary(
                durationSeconds=12.5, streamCount=2, codecs=("h264", "aac"), container="mp4"
            )

        monkeypatch.setattr(
            ProtocolServer, "_select_download_engine", _select_stub(_FakeEngine())
        )
        monkeypatch.setattr("mediatrace_worker.protocol.server.validate_output", _fake_validate)

        params = DownloadStartParams.model_validate(params_dict)
        await server._run_download(params.operationId, params)  # pyright: ignore[reportPrivateUsage]

        frames = await _read_all_frames(output)
        events = [f for f in frames if f.get("kind") == "event"]
        assert any(e["event"] == "download.evidence" for e in events)
        terminal = _terminal_event(frames)
        assert terminal["event"] == "download.completed"
        assert "error" not in terminal["payload"]
        assert terminal["payload"]["ffprobe"]["durationSeconds"] == 12.5
        assert terminal["payload"]["ffprobe"]["streamCount"] == 2

    async def test_download_start_accepts_and_run_download_produces_completed(
        self, monkeypatch: pytest.MonkeyPatch, _lease_root: Path
    ) -> None:
        server, output = await _initialized_server()
        params_dict = _download_params(_lease_root, engine="Httpx")

        async def _fake_validate(path: Path, *, timeout_seconds: float) -> FfprobeSummary:
            return FfprobeSummary(
                durationSeconds=1.0, streamCount=1, codecs=("h264",), container="mp4"
            )

        monkeypatch.setattr(
            ProtocolServer, "_select_download_engine", _select_stub(_FakeEngine())
        )
        monkeypatch.setattr("mediatrace_worker.protocol.server.validate_output", _fake_validate)

        request = RequestEnvelope(
            protocol="1.0", kind="request", id="dl", method="download.start", params=params_dict
        )
        result = await server._download_start(request)  # pyright: ignore[reportPrivateUsage]
        assert result == {"operationId": params_dict["operationId"], "accepted": True}

        task = server.operations._tasks[params_dict["operationId"]]  # pyright: ignore[reportPrivateUsage]
        await task

        frames = await _read_all_frames(output)
        terminal = _terminal_event(frames)
        assert terminal["event"] == "download.completed"


class TestRunDownloadFailureModes:
    async def test_missing_url_lease_fails_closed_with_sec001(
        self, _lease_root: Path
    ) -> None:
        server, output = await _initialized_server()
        params_dict = _download_params(_lease_root, engine="Httpx")
        params_dict["secretLeases"] = []  # strip the direct-url lease _build_download_context needs

        params = DownloadStartParams.model_validate(params_dict)
        await server._run_download(params.operationId, params)  # pyright: ignore[reportPrivateUsage]

        frames = await _read_all_frames(output)
        terminal = _terminal_event(frames)
        assert terminal["event"] == "download.failed"
        assert terminal["payload"]["error"]["code"] == "SEC-001"

    async def test_engine_error_produces_failed_event_with_typed_code(
        self, monkeypatch: pytest.MonkeyPatch, _lease_root: Path
    ) -> None:
        server, output = await _initialized_server()
        params_dict = _download_params(_lease_root, engine="Httpx")
        fake = _FakeEngine(
            error=DownloadEngineError("DL-003", "signed url expired", is_retryable=True)
        )
        monkeypatch.setattr(ProtocolServer, "_select_download_engine", _select_stub(fake))

        params = DownloadStartParams.model_validate(params_dict)
        await server._run_download(params.operationId, params)  # pyright: ignore[reportPrivateUsage]

        frames = await _read_all_frames(output)
        terminal = _terminal_event(frames)
        assert terminal["event"] == "download.failed"
        assert terminal["payload"]["error"]["code"] == "DL-003"
        assert terminal["payload"]["error"]["isRetryable"] is True
        assert terminal["payload"]["error"]["recommendedAction"] == "Reanalyze"

    async def test_unexpected_exception_never_leaks_raw_message_or_url(
        self, monkeypatch: pytest.MonkeyPatch, _lease_root: Path
    ) -> None:
        """Regression test for the exact bug found during GOAL 9 review: a non-
        DownloadEngineError exception must never put its raw str(exc) - which can
        contain the resolved URL/headers from a third-party library's own error
        message - onto the wire unredacted."""
        server, output = await _initialized_server()
        params_dict = _download_params(_lease_root, engine="Httpx")
        leaked_url = "https://cdn.example.com/fixture.mp4?token=super-secret-value"
        fake = _FakeEngine(error=RuntimeError(f"connection reset while fetching {leaked_url}"))
        monkeypatch.setattr(ProtocolServer, "_select_download_engine", _select_stub(fake))

        params = DownloadStartParams.model_validate(params_dict)
        await server._run_download(params.operationId, params)  # pyright: ignore[reportPrivateUsage]

        frames = await _read_all_frames(output)
        terminal = _terminal_event(frames)
        assert terminal["event"] == "download.failed"
        error = terminal["payload"]["error"]
        assert error["code"] == "DL-001"
        assert "super-secret-value" not in error["safeTechnicalMessage"]
        assert leaked_url not in error["safeTechnicalMessage"]
        assert "RuntimeError" in error["safeTechnicalMessage"]
        # The whole frame stream (not just the parsed error dict) must never contain
        # the secret token, in case some other field accidentally carried it.
        raw_frames_text = json.dumps(frames)
        assert "super-secret-value" not in raw_frames_text


class TestFfmpegEngineSummaryReuse:
    async def test_ffmpeg_engine_reuses_own_summary_without_revalidating(
        self, monkeypatch: pytest.MonkeyPatch, _lease_root: Path
    ) -> None:
        server, output = await _initialized_server()
        params_dict = _download_params(_lease_root, engine="Ffmpeg")
        fake = _FakeEngine(
            extra={"durationSeconds": 42.0, "streamCount": 2, "codecs": ["h264", "aac"]}
        )

        def _validate_output_must_not_be_called(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("validate_output must not be called again for the Ffmpeg engine")

        monkeypatch.setattr(ProtocolServer, "_select_download_engine", _select_stub(fake))
        monkeypatch.setattr(
            "mediatrace_worker.protocol.server.validate_output", _validate_output_must_not_be_called
        )

        params = DownloadStartParams.model_validate(params_dict)
        await server._run_download(params.operationId, params)  # pyright: ignore[reportPrivateUsage]

        frames = await _read_all_frames(output)
        terminal = _terminal_event(frames)
        assert terminal["event"] == "download.completed"
        assert terminal["payload"]["ffprobe"]["durationSeconds"] == 42.0
        assert terminal["payload"]["ffprobe"]["streamCount"] == 2
        assert terminal["payload"]["ffprobe"]["codecs"] == ["h264", "aac"]
