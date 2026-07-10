from __future__ import annotations

import asyncio
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

_READ_CHUNK_BYTES = 64 * 1024
_ALLOWED_ENV_KEYS = frozenset(
    {
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "PATH",
        "COMSPEC",
        "PATHEXT",
        "NUMBER_OF_PROCESSORS",
        "LANG",
    }
)
_FORBIDDEN_ENV_KEYS = frozenset(
    {
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "PYTHONPATH",
        "PYTHONHOME",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "YTDLP_PLUGIN_DIR",
    }
)


class ProcessOutputLimitExceeded(RuntimeError):
    pass


@dataclass(slots=True, frozen=True)
class ToolEnvironment:
    values: Mapping[str, str]


def build_minimal_tool_environment(additional: Mapping[str, str] | None = None) -> ToolEnvironment:
    values = {key: value for key, value in os.environ.items() if key.upper() in _ALLOWED_ENV_KEYS}
    for key, value in (additional or {}).items():
        upper = key.upper()
        if upper in _FORBIDDEN_ENV_KEYS or upper not in _ALLOWED_ENV_KEYS:
            raise ValueError(f"environment key is not allowed: {key}")
        values[key] = value
    return ToolEnvironment(values=values)


@dataclass(slots=True, frozen=True)
class ProcessResult:
    exit_code: int
    stdout: bytes
    stderr: bytes


async def _read_bounded(stream: asyncio.StreamReader, *, limit: int, stream_name: str) -> bytes:
    if limit < 0:
        raise ValueError("output limit must be non-negative")
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await stream.read(_READ_CHUNK_BYTES)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > limit:
            raise ProcessOutputLimitExceeded(
                f"child process {stream_name} exceeded configured limit of {limit} bytes"
            )
        chunks.append(chunk)


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        process.kill()
        await process.wait()


async def run_allowlisted_process(
    executable: Path,
    arguments: Sequence[str],
    *,
    cwd: Path,
    environment: ToolEnvironment,
    timeout_seconds: float,
    stdout_limit: int = 8 * 1024 * 1024,
    stderr_limit: int = 8 * 1024 * 1024,
) -> ProcessResult:
    """Run one hash-verified tool without a shell and with bounded output.

    The .NET host must put the worker in a kill-on-close Windows Job Object so all
    descendants are terminated on cancellation or host failure.
    """
    if not executable.is_absolute() or not cwd.is_absolute():
        raise ValueError("executable and cwd must be absolute")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if _FORBIDDEN_ENV_KEYS.intersection(key.upper() for key in environment.values):
        raise ValueError("forbidden environment key")
    process = await asyncio.create_subprocess_exec(
        str(executable),
        *arguments,
        cwd=str(cwd),
        env=dict(environment.values),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    if process.stdout is None or process.stderr is None:
        await _stop_process(process)
        raise RuntimeError("child process pipes were not created")
    stdout_task = asyncio.create_task(
        _read_bounded(process.stdout, limit=stdout_limit, stream_name="stdout")
    )
    stderr_task = asyncio.create_task(
        _read_bounded(process.stderr, limit=stderr_limit, stream_name="stderr")
    )
    wait_task = asyncio.create_task(process.wait())
    try:
        async with asyncio.timeout(timeout_seconds):
            stdout, stderr, exit_code = await asyncio.gather(stdout_task, stderr_task, wait_task)
    except (TimeoutError, ProcessOutputLimitExceeded, asyncio.CancelledError):
        await _stop_process(process)
        for task in (stdout_task, stderr_task, wait_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(stdout_task, stderr_task, wait_task, return_exceptions=True)
        raise
    return ProcessResult(exit_code=exit_code, stdout=stdout, stderr=stderr)
