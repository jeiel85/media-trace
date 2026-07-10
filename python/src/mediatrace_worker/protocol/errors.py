from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True, frozen=True)
class WorkerRpcError(Exception):
    code: str
    safe_message: str
    detail: dict[str, Any] | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.safe_message}
        if self.detail:
            payload["detail"] = self.detail
        return payload
