from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class WorkerRpcError(Exception):
    # NOT frozen: Python's own exception machinery mutates instances in place
    # (__traceback__, __cause__, __context__) whenever an exception is re-raised or
    # propagates through a generator/context-manager boundary. frozen=True blocks
    # those interpreter-internal writes too, not just application code, and crashes
    # with FrozenInstanceError the moment this error is ever re-thrown rather than
    # caught at the exact frame it was raised in (confirmed empirically: reproduces
    # reliably once a WorkerRpcError propagates through pytest-asyncio's
    # generator-based fixture teardown).
    code: str
    safe_message: str
    detail: dict[str, Any] | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.safe_message}
        if self.detail:
            payload["detail"] = self.detail
        return payload
