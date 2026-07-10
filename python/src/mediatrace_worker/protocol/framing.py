from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, BinaryIO, NoReturn, cast

MAX_HEADER_BYTES = 8 * 1024
DEFAULT_MAX_FRAME_BYTES = 8 * 1024 * 1024


class FramingError(ValueError):
    """Raised when an IPC frame violates the protocol contract."""


def _read_exactly(stream: BinaryIO, length: int) -> bytes:
    chunks: list[bytes] = []
    remaining = length
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            raise FramingError("unexpected EOF in payload")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


@dataclass(slots=True)
class FrameReader:
    stream: BinaryIO
    max_frame_bytes: int = DEFAULT_MAX_FRAME_BYTES

    async def read(self) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._read_sync)

    def _read_sync(self) -> dict[str, Any] | None:
        headers: dict[str, str] = {}
        consumed = 0
        while True:
            line = self.stream.readline(MAX_HEADER_BYTES + 1)
            if line == b"":
                if not headers:
                    return None
                self._raise("unexpected EOF in headers")
            consumed += len(line)
            if consumed > MAX_HEADER_BYTES:
                self._raise("headers exceed limit")
            if line in (b"\r\n", b"\n"):
                break
            try:
                name, value = line.decode("ascii").split(":", 1)
            except (UnicodeDecodeError, ValueError) as exc:
                raise FramingError("invalid header") from exc
            normalized_name = name.strip().lower()
            if normalized_name in headers:
                self._raise(f"duplicate header: {normalized_name}")
            headers[normalized_name] = value.strip()
        if set(headers) - {"content-length", "content-type"}:
            self._raise("unsupported header")
        try:
            length = int(headers["content-length"])
        except (KeyError, ValueError) as exc:
            raise FramingError("missing or invalid Content-Length") from exc
        if length < 2 or length > self.max_frame_bytes:
            self._raise("frame length outside limit")
        payload = _read_exactly(self.stream, length)
        try:
            value = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FramingError("invalid UTF-8 JSON payload") from exc
        if not isinstance(value, dict):
            self._raise("top-level payload must be an object")
        return cast(dict[str, Any], value)

    @staticmethod
    def _raise(message: str) -> NoReturn:
        raise FramingError(message)


@dataclass(slots=True)
class FrameWriter:
    stream: BinaryIO
    max_frame_bytes: int = DEFAULT_MAX_FRAME_BYTES
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)

    async def write(self, value: dict[str, Any]) -> None:
        payload = json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        if len(payload) < 2 or len(payload) > self.max_frame_bytes:
            raise FramingError("frame length outside limit")
        header = (
            f"Content-Length: {len(payload)}\r\n"
            "Content-Type: application/json; charset=utf-8\r\n"
            "\r\n"
        ).encode("ascii")
        async with self._lock:
            await asyncio.to_thread(self._write_sync, header + payload)

    def _write_sync(self, data: bytes) -> None:
        self.stream.write(data)
        self.stream.flush()
