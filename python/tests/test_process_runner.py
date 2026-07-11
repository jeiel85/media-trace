from __future__ import annotations

import sys
from pathlib import Path

import pytest

from mediatrace_worker.tooling.process_runner import (
    ProcessOutputLimitExceeded,
    build_minimal_tool_environment,
    run_allowlisted_process,
)


@pytest.mark.asyncio
async def test_captures_bounded_stdout(tmp_path: Path) -> None:
    result = await run_allowlisted_process(
        Path(sys.executable).resolve(),
        ("-c", "print('media-trace')"),
        cwd=tmp_path.resolve(),
        environment=build_minimal_tool_environment(),
        timeout_seconds=5,
        stdout_limit=1024,
        stderr_limit=1024,
    )
    assert result.exit_code == 0 and result.stdout.strip() == b"media-trace"


@pytest.mark.asyncio
async def test_stops_when_stdout_limit_is_exceeded(tmp_path: Path) -> None:
    with pytest.raises(ProcessOutputLimitExceeded, match="stdout"):
        await run_allowlisted_process(
            Path(sys.executable).resolve(),
            ("-c", "import sys; sys.stdout.write('x'*4096); sys.stdout.flush()"),
            cwd=tmp_path.resolve(),
            environment=build_minimal_tool_environment(),
            timeout_seconds=5,
            stdout_limit=128,
            stderr_limit=1024,
        )


@pytest.mark.asyncio
async def test_stops_on_timeout(tmp_path: Path) -> None:
    with pytest.raises(TimeoutError):
        await run_allowlisted_process(
            Path(sys.executable).resolve(),
            ("-c", "import time; time.sleep(10)"),
            cwd=tmp_path.resolve(),
            environment=build_minimal_tool_environment(),
            timeout_seconds=0.05,
        )


def test_rejects_ambient_proxy_environment() -> None:
    with pytest.raises(ValueError, match="not allowed"):
        build_minimal_tool_environment({"HTTPS_PROXY": "http://proxy.invalid"})


@pytest.mark.asyncio
async def test_hostile_argument_is_never_shell_interpreted(tmp_path: Path) -> None:
    """A hostile title/URL/header value must reach the child process as one literal
    argv element, never as shell syntax - run_allowlisted_process uses
    asyncio.create_subprocess_exec (the ArgumentList equivalent), which never invokes
    a shell, so this must hold even for a string built entirely out of shell
    metacharacters. Proven two ways: (1) the child echoes sys.argv[1] back out
    byte-for-byte, so nothing was split/re-parsed; (2) a marker file that a shell
    WOULD have created via the embedded "&"/backtick/$() sequences never appears.
    """
    marker = tmp_path / "should-not-exist.txt"
    hostile_argument = (
        f'innocuous-title" & echo pwned > "{marker}" & $(echo pwned) & `echo pwned` & "'
        "; rm -rf /tmp/pwned && echo pwned"
    )

    result = await run_allowlisted_process(
        Path(sys.executable).resolve(),
        ("-c", "import sys; sys.stdout.write(sys.argv[1])", hostile_argument),
        cwd=tmp_path.resolve(),
        environment=build_minimal_tool_environment(),
        timeout_seconds=5,
    )

    assert result.exit_code == 0
    assert result.stdout.decode("utf-8") == hostile_argument
    assert not marker.exists()
