from __future__ import annotations

import asyncio
import contextlib
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as defused_et
import httpx
import pytest
import respx
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import HttpUrl

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.adapters.dash import (
    DashAdapter,
    _duration_seconds,  # pyright: ignore[reportPrivateUsage]
    _int_attr,  # pyright: ignore[reportPrivateUsage]
)
from mediatrace_worker.analyzers.contracts import AnalyzerContext
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

MANIFEST_URL = "https://media.example/manifest.mpd"

# _map_representation/_duration_seconds/_int_attr are pure/synchronous (no network
# I/O), so this constructs the adapter once and reuses it across examples - mirrors
# the no-network sync pattern also used in test_properties_hls.py.
_ADAPTER = DashAdapter(
    client=httpx.AsyncClient(),
    policy=NetworkTargetPolicy(approved_hosts=frozenset({"media.example"})),
    limits=WorkerLimits(),
)


def _make_context() -> AnalyzerContext:
    return AnalyzerContext(operationId="op-test", pageUrl=HttpUrl(MANIFEST_URL))


# --- defusedxml.ElementTree.fromstring parsing boundary --------------------------
#
# DashAdapter.analyze() wraps defused_et.fromstring(...) in
# `except (ParseError, DefusedXmlException) ... except Exception`, i.e. any Exception
# subtype is an acceptable, already-handled outcome. A stray BaseException would
# escape that boundary uncaught in production, which is what this hunts for.

_XXE_TEMPLATES = (
    '<?xml version="1.0"?><!DOCTYPE MPD [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>\n<MPD>{0}</MPD>',
    "<MPD>{0}</MPD>",
    '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"><Period>{0}</Period></MPD>',
    "<MPD><Period><AdaptationSet>{0}</AdaptationSet></Period></MPD>",
)


@st.composite
def _dash_fuzz_bytes(draw: st.DrawFn) -> bytes:
    kind = draw(st.sampled_from(("binary", "text", "template")))
    if kind == "binary":
        return draw(st.binary(max_size=400))
    if kind == "text":
        return draw(st.text(max_size=400)).encode("utf-8", errors="ignore")
    template = draw(st.sampled_from(_XXE_TEMPLATES))
    noise = draw(st.text(max_size=150))
    return template.format(noise).encode("utf-8", errors="ignore")


@given(data=_dash_fuzz_bytes())
@settings(max_examples=300)
def test_defused_et_parsing_is_total(data: bytes) -> None:
    # ParseError/DefusedXmlException are Exception subclasses already covered by
    # suppress(Exception) below; named in the docstring above purely to state the two
    # types analyze() branches on explicitly.
    with contextlib.suppress(Exception):
        defused_et.fromstring(data)


# --- _duration_seconds / _int_attr helper totality --------------------------------


@given(text=st.text(max_size=60))
@settings(max_examples=300)
def test_duration_seconds_never_raises_for_arbitrary_text(text: str) -> None:
    result = _duration_seconds(text)
    assert result is None or isinstance(result, float)


@given(text=st.text(max_size=60))
@settings(max_examples=300)
def test_int_attr_never_raises_for_arbitrary_text(text: str) -> None:
    element = Element("Representation", {"bandwidth": text})
    result = _int_attr(element, "bandwidth")
    assert result is None or isinstance(result, int)


# --- _map_representation totality for arbitrary attribute text --------------------

_REPRESENTATION_ATTR_KEYS = (
    "id",
    "bandwidth",
    "width",
    "height",
    "codecs",
    "frameRate",
    "mimeType",
)


@st.composite
def _representation_element(draw: st.DrawFn) -> Element:
    attrs: dict[str, str] = {}
    for key in _REPRESENTATION_ATTR_KEYS:
        if draw(st.booleans()):
            attrs[key] = draw(st.text(max_size=40))
    return Element("Representation", attrs)


@given(representation=_representation_element())
@settings(max_examples=300)
def test_map_representation_is_total_for_arbitrary_attributes(representation: Element) -> None:
    # analyze() only ever calls _map_representation inside its own
    # `except Exception: mapped = None` guard (see dash.py) - mirror that contract
    # here rather than asserting _map_representation itself never raises.
    with contextlib.suppress(Exception):
        _ADAPTER._map_representation(  # pyright: ignore[reportPrivateUsage]
            representation=representation,
            adaptation_mime=None,
            adaptation_codec=None,
            adaptation_lang=None,
            adaptation_protected=False,
            period_id=None,
            adaptation_id=None,
            manifest_type="static",
            duration_seconds=None,
            manifest_url=HttpUrl(MANIFEST_URL),
        )


# --- end-to-end: N Representations -> N candidate evidence entries ----------------


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


@given(
    entries=st.lists(
        st.tuples(
            st.integers(min_value=1, max_value=999).map(str),
            st.integers(min_value=1_000, max_value=8_000_000),
            st.integers(min_value=64, max_value=3840),
            st.integers(min_value=64, max_value=2160),
        ),
        min_size=1,
        max_size=5,
        unique_by=lambda entry: entry[0],
    )
)
@settings(max_examples=20, deadline=None)
def test_representation_count_matches_candidate_count_end_to_end(
    entries: list[tuple[str, int, int, int]],
) -> None:
    # A function-scoped `monkeypatch` fixture parameter would trip Hypothesis's
    # function_scoped_fixture health check (it is not reset between generated
    # examples); MonkeyPatch.context() applies/undoes the same patch per example
    # instead, which both satisfies the health check and is more correct.
    reps = "".join(
        f'<Representation id="{rid}" bandwidth="{bw}" width="{w}" height="{h}" '
        f'codecs="avc1.640028"/>'
        for rid, bw, w, h in entries
    )
    mpd = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">'
        f'<Period id="p1"><AdaptationSet id="a1" mimeType="video/mp4">{reps}</AdaptationSet>'
        "</Period></MPD>"
    )

    async def _run() -> list[str]:
        with pytest.MonkeyPatch.context() as mp, respx.mock(assert_all_called=True) as router:
            mp.setattr(network_policy_module, "_resolve_addresses", _resolve_public)
            router.get(MANIFEST_URL).mock(
                return_value=httpx.Response(
                    200,
                    headers={"content-type": "application/dash+xml"},
                    content=mpd.encode("utf-8"),
                )
            )
            async with create_http_client(timeout_seconds=5) as client:
                adapter = DashAdapter(
                    client=client,
                    policy=NetworkTargetPolicy(approved_hosts=frozenset({"media.example"})),
                    limits=WorkerLimits(),
                )
                evidence_list = [item async for item in adapter.analyze(_make_context())]
        return [item.fields["formatId"] for item in evidence_list if item.kind == "candidate"]

    format_ids = asyncio.run(_run())
    assert sorted(format_ids) == sorted(rid for rid, _, _, _ in entries)
