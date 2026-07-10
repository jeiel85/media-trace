from __future__ import annotations

import asyncio

import pytest

from mediatrace_worker.core.operations import OperationRegistry


@pytest.mark.asyncio
async def test_operation_registry_start_duplicate_cancel_and_remove() -> None:
    registry = OperationRegistry()
    started = asyncio.Event()
    release = asyncio.Event()

    async def work() -> str:
        started.set()
        await release.wait()
        return "done"

    task = await registry.start("op-1", work)
    await started.wait()
    with pytest.raises(ValueError):
        await registry.start("op-1", work)
    assert await registry.cancel("missing") is False
    assert await registry.cancel("op-1") is True
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0)
    replacement = await registry.start("op-1", work)
    release.set()
    assert await replacement == "done"
    await asyncio.sleep(0)
    assert await registry.cancel("op-1") is False


@pytest.mark.asyncio
async def test_operation_registry_cancel_all() -> None:
    registry = OperationRegistry()
    blocker = asyncio.Event()

    async def work() -> None:
        await blocker.wait()

    first = await registry.start("first", work)
    second = await registry.start("second", work)
    await asyncio.sleep(0)
    await registry.cancel_all()
    assert first.cancelled() and second.cancelled()
    await registry.cancel_all()
