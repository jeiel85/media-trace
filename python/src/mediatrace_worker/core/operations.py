from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any, TypeVar, cast

T = TypeVar("T")


def _empty_task_registry() -> dict[str, asyncio.Task[object]]:
    return {}


@dataclass(slots=True)
class OperationRegistry:
    _tasks: dict[str, asyncio.Task[object]] = field(default_factory=_empty_task_registry)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def active_count(self) -> int:
        return len(self._tasks)

    async def start(
        self,
        operation_id: str,
        factory: Callable[[], Coroutine[Any, Any, T]],
    ) -> asyncio.Task[T]:
        async with self._lock:
            if operation_id in self._tasks:
                raise ValueError(f"operation already exists: {operation_id}")
            task: asyncio.Task[T] = asyncio.create_task(factory(), name=f"operation:{operation_id}")
            self._tasks[operation_id] = cast(asyncio.Task[object], task)
            task.add_done_callback(lambda _: asyncio.create_task(self._remove(operation_id)))
            return task

    async def cancel(self, operation_id: str) -> bool:
        async with self._lock:
            task = self._tasks.get(operation_id)
            if task is None:
                return False
            task.cancel()
            return True

    async def cancel_all(self) -> None:
        async with self._lock:
            tasks = tuple(self._tasks.values())
            for task in tasks:
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _remove(self, operation_id: str) -> None:
        async with self._lock:
            self._tasks.pop(operation_id, None)
