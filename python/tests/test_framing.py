from __future__ import annotations

import asyncio
from io import BytesIO
from typing import cast

import pytest

from mediatrace_worker.protocol.framing import FrameReader, FrameWriter, FramingError


def frame(payload: bytes) -> bytes:
    return f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload


class ShortReadBytesIO(BytesIO):
    def read(self, size: int | None = -1) -> bytes:
        effective = -1 if size is None else size
        return super().read(1 if effective > 1 else effective)


@pytest.mark.asyncio
async def test_reads_json_object_across_partial_reads() -> None:
    reader = FrameReader(ShortReadBytesIO(frame(b'{"kind":"request"}')))
    assert await reader.read() == {"kind": "request"}


@pytest.mark.asyncio
async def test_writer_and_reader_round_trip_unicode() -> None:
    stream = BytesIO()
    await FrameWriter(stream).write({"message": "한글"})
    stream.seek(0)
    assert await FrameReader(stream).read() == {"message": "한글"}


@pytest.mark.asyncio
async def test_writer_serializes_concurrent_frames() -> None:
    stream = BytesIO()
    writer = FrameWriter(stream)
    await asyncio.gather(*(writer.write({"value": index}) for index in range(20)))
    stream.seek(0)
    reader = FrameReader(stream)
    values: list[int] = []
    while (item := await reader.read()) is not None:
        values.append(cast(int, item["value"]))
    assert sorted(values) == list(range(20))


@pytest.mark.asyncio
async def test_rejects_oversized_frame() -> None:
    with pytest.raises(FramingError, match="outside limit"):
        await FrameReader(BytesIO(b"Content-Length: 9\r\n\r\n"), max_frame_bytes=8).read()


@pytest.mark.asyncio
async def test_rejects_duplicate_header() -> None:
    with pytest.raises(FramingError, match="duplicate header"):
        await FrameReader(BytesIO(b"Content-Length: 2\r\nContent-Length: 2\r\n\r\n{}")).read()


@pytest.mark.asyncio
async def test_rejects_non_object_payload() -> None:
    with pytest.raises(FramingError, match="top-level"):
        await FrameReader(BytesIO(frame(b"[]"))).read()


@pytest.mark.asyncio
async def test_returns_none_on_clean_eof() -> None:
    assert await FrameReader(BytesIO(b"")).read() is None


@pytest.mark.asyncio
async def test_rejects_missing_content_length() -> None:
    with pytest.raises(FramingError, match="missing or invalid Content-Length"):
        await FrameReader(BytesIO(b"Content-Type: text/plain\r\n\r\n{}")).read()


@pytest.mark.asyncio
async def test_rejects_negative_content_length() -> None:
    with pytest.raises(FramingError, match="outside limit"):
        await FrameReader(BytesIO(b"Content-Length: -1\r\n\r\n")).read()


@pytest.mark.asyncio
async def test_rejects_unsupported_header() -> None:
    with pytest.raises(FramingError, match="unsupported header"):
        await FrameReader(BytesIO(b"Content-Length: 2\r\nX-Custom: v\r\n\r\n{}")).read()


@pytest.mark.asyncio
async def test_rejects_trailing_garbage_after_headers() -> None:
    with pytest.raises(FramingError, match="missing or invalid Content-Length"):
        await FrameReader(BytesIO(b"\r\nContent-Length: 2\r\n\r\n{}")).read()


@pytest.mark.asyncio
async def test_rejects_invalid_json() -> None:
    payload = b"not json"
    raw = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload
    with pytest.raises(FramingError, match="invalid UTF-8 JSON"):
        await FrameReader(BytesIO(raw)).read()


@pytest.mark.asyncio
async def test_rejects_invalid_utf8() -> None:
    raw = b"Content-Length: 3\r\n\r\n\xff\xfe\xfd"
    with pytest.raises(FramingError, match="invalid UTF-8 JSON"):
        await FrameReader(BytesIO(raw)).read()


@pytest.mark.asyncio
async def test_round_trip_nested_structures() -> None:
    stream = BytesIO()
    original = {"a": [1, 2, 3], "b": {"nested": True}, "c": "hello"}
    await FrameWriter(stream).write(original)
    stream.seek(0)
    assert await FrameReader(stream).read() == original


@pytest.mark.asyncio
async def test_content_type_header_is_accepted() -> None:
    payload = b'{"ok":true}'
    raw = (
        f"Content-Length: {len(payload)}\r\nContent-Type: application/json; charset=utf-8\r\n\r\n"
    ).encode("ascii") + payload
    assert await FrameReader(BytesIO(raw)).read() == {"ok": True}


@pytest.mark.asyncio
async def test_multiple_frames_sequential() -> None:
    stream = BytesIO()
    await FrameWriter(stream).write({"first": 1})
    await FrameWriter(stream).write({"second": 2})
    stream.seek(0)
    reader = FrameReader(stream)
    assert await reader.read() == {"first": 1}
    assert await reader.read() == {"second": 2}
    assert await reader.read() is None


@pytest.mark.asyncio
async def test_rejects_header_exceeding_limit() -> None:
    big_header = "X-Big: " + "x" * 9000
    raw = f"{big_header}\r\n\r\n".encode("ascii") + b"{}"
    with pytest.raises(FramingError, match="headers exceed limit"):
        await FrameReader(BytesIO(raw)).read()
