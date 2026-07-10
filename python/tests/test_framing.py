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
