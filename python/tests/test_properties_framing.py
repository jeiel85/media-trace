from __future__ import annotations

import asyncio
from io import BytesIO
from typing import Any, cast

from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.strategies import SearchStrategy
from hypothesis_jsonschema import from_schema  # pyright: ignore[reportUnknownVariableType]

from mediatrace_worker.protocol.framing import FrameReader, FrameWriter, FramingError

# A bounded, non-recursive JSON Schema (arrays/objects capped in width and depth) so
# generated payloads stay small and fast to round-trip through the real byte-level
# framing wire format (Content-Length-prefixed JSON), while still covering every JSON
# value shape - string/number/boolean/null/array/object - the framing layer must
# preserve exactly.
_LEAF_SCHEMA: dict[str, Any] = {"type": ["string", "integer", "number", "boolean", "null"]}
_FRAME_PAYLOAD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "maxLength": 40},
        "id": {"type": "integer"},
        "ok": {"type": "boolean"},
        "note": {"type": ["string", "null"], "maxLength": 200},
        "items": {"type": "array", "items": _LEAF_SCHEMA, "maxItems": 6},
        "fields": {
            "type": "object",
            "additionalProperties": _LEAF_SCHEMA,
            "maxProperties": 6,
        },
    },
    "additionalProperties": False,
}


async def _round_trip(value: dict[str, Any]) -> dict[str, Any] | None:
    stream = BytesIO()
    await FrameWriter(stream).write(value)
    stream.seek(0)
    return await FrameReader(stream).read()


def _payload_strategy() -> SearchStrategy[dict[str, Any]]:
    # hypothesis-jsonschema ships no type stubs/py.typed marker (same class of gap as
    # isodate in dash.py), which taints from_schema()'s inferred type; the cast
    # restores the real runtime shape guaranteed by an object-typed schema.
    strategy = from_schema(_FRAME_PAYLOAD_SCHEMA)  # pyright: ignore[reportUnknownVariableType]
    return cast("SearchStrategy[dict[str, Any]]", strategy)


@given(value=_payload_strategy())
@settings(max_examples=200)
def test_frame_writer_reader_round_trips_any_json_object(value: dict[str, Any]) -> None:
    assert asyncio.run(_round_trip(value)) == value


@st.composite
def _truncated_frame(draw: st.DrawFn) -> bytes:
    payload = draw(st.binary(min_size=0, max_size=200))
    header = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii")
    full = header + payload
    cut = draw(st.integers(min_value=0, max_value=len(full)))
    return full[:cut]


@st.composite
def _garbage_header_block(draw: st.DrawFn) -> bytes:
    lines = draw(st.lists(st.text(max_size=60), min_size=0, max_size=6))
    body = "\r\n".join(lines).encode("utf-8", errors="ignore") + b"\r\n\r\n"
    tail = draw(st.binary(max_size=100))
    return body + tail


async def _read_all(data: bytes) -> list[dict[str, Any] | None]:
    reader = FrameReader(BytesIO(data))
    results: list[dict[str, Any] | None] = []
    while True:
        try:
            item = await reader.read()
        except FramingError:
            return results
        if item is None:
            results.append(None)
            return results
        results.append(item)


@given(
    data=st.one_of(
        st.binary(max_size=300),
        _truncated_frame(),
        _garbage_header_block(),
    )
)
@settings(max_examples=300)
def test_frame_reader_never_raises_uncaught_for_malformed_input(data: bytes) -> None:
    # FrameReader's own contract (see framing.py) is: raise FramingError, return a
    # dict, or return None on clean EOF - never anything else. FramingError alone
    # aborts iteration in _read_all above, so a clean return here already proves no
    # other exception type escaped for this input.
    result = asyncio.run(_read_all(data))
    assert isinstance(result, list)
    for item in result:
        assert item is None or isinstance(item, dict)
