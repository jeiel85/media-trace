"""MT-113: first-party adapter conformance test kit.

docs/design/35-python-adapter-implementation-blueprint.md section 11 ("Adapter test
matrix") lists nine behaviors every first-party adapter must satisfy. Most need
adapter-specific fixtures (happy-path payloads, protected-media regressions, mapping
snapshots) and are covered per-adapter elsewhere (test_adapters.py,
test_declarative_rule_analyzer.py). This file holds only the subset that genuinely
generalizes across every currently-registered adapter without adapter-specific
knowledge, parametrized over one shared subject list so each check runs once per
adapter with its own attributable test ID:

- adapter_id/.id shape + registry determinism (matrix row: none specific, sanity floor);
- exception isolation for a syntactically-valid, semantically-unreachable context
  (matrix row: cancellation/timeout is separate, this is the "never raises" half of
  FR-093/AT-030's per-adapter isolation guarantee);
- secret/request-detail redaction canary on any engine.failure evidence produced
  (matrix row: "secret redaction canary");
- AnalyzerEvidence schema self-consistency round-trip (matrix row: "mapping contract
  snapshot", cheap generic half - not a full per-field snapshot);
- cancellation responsiveness - skipped, see the reason on that test.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import cast

import pytest
from pydantic import HttpUrl

from mediatrace_worker.adapters.registry import create_default_registry
from mediatrace_worker.analyzers.contracts import Analyzer, AnalyzerContext, AnalyzerEvidence
from mediatrace_worker.analyzers.declarative_rule_analyzer import DeclarativeRuleAnalyzer
from mediatrace_worker.core.limits import WorkerLimits
from mediatrace_worker.http.client_factory import create_http_client
from mediatrace_worker.rules.loader import SiteRuleLoader
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

# Established convention for a syntactically-valid, guaranteed-unreachable context
# (grepped from tests/MediaTrace.PythonBridge.Tests/WorkerIpcClientIntegrationTests.cs
# and tests/MediaTrace.App.UiTests/AnalyzeViewModelTests.cs - .invalid is an IANA
# reserved TLD per RFC 2606, so it fails fast at DNS resolution with no real network
# dependency and no risk of ever accidentally resolving).
_UNREACHABLE_URL = "https://mediatrace-integration-test.invalid/watch"
_UNREACHABLE_HOST = "mediatrace-integration-test.invalid"

# A path or query component appearing right after the bare host in serialized evidence
# means raw request detail (redirect target, query string that could carry a secret)
# leaked through instead of being redacted/omitted - the test context's own URL is
# host-only-plus-"/watch" so any evidence reproducing that "/watch" or adding a "?"
# query is evidence of the adapter echoing more of the request than the bare host.
_LEAKED_PATH_OR_QUERY_RE = re.compile(re.escape(_UNREACHABLE_HOST) + r"[/?]")

# Deliberately a path that never exists, so SiteRuleLoader.load_all() returns [] and
# DeclarativeRuleAnalyzer.analyze() always short-circuits before touching the network -
# an empty rule set makes this a safe no-op conformance subject (MT-113 task brief).
_EMPTY_RULES_ROOT = Path(__file__).parent / "_no_such_rules_dir_for_adapter_conformance"

_REGISTRY_ADAPTERS: tuple[Analyzer, ...] = cast(
    "tuple[Analyzer, ...]", create_default_registry(NetworkTargetPolicy()).adapters
)
_SUBJECTS: tuple[Analyzer, ...] = (
    *_REGISTRY_ADAPTERS,
    DeclarativeRuleAnalyzer(
        create_http_client(timeout_seconds=5),
        NetworkTargetPolicy(),
        WorkerLimits(),
        SiteRuleLoader(root=_EMPTY_RULES_ROOT),
    ),
)
_SUBJECT_IDS: list[str] = [subject.id for subject in _SUBJECTS]


def _unreachable_context() -> AnalyzerContext:
    return AnalyzerContext(operationId="op-conformance", pageUrl=HttpUrl(_UNREACHABLE_URL))


@pytest.mark.parametrize("subject", _SUBJECTS, ids=_SUBJECT_IDS)
def test_adapter_id_is_nonempty_string(subject: Analyzer) -> None:
    assert isinstance(subject.id, str)
    assert subject.id != ""


def test_create_default_registry_ids_are_deterministic_across_calls() -> None:
    first = create_default_registry(NetworkTargetPolicy())
    second = create_default_registry(NetworkTargetPolicy())

    first_ids = {adapter.adapter_id for adapter in first.adapters}
    second_ids = {adapter.adapter_id for adapter in second.adapters}

    assert first_ids == second_ids
    assert first_ids  # non-empty: a registry with zero adapters is not "deterministic", it's broken


@pytest.mark.parametrize("subject", _SUBJECTS, ids=_SUBJECT_IDS)
async def test_analyze_never_raises_for_unreachable_host(subject: Analyzer) -> None:
    context = _unreachable_context()
    # An uncaught exception from this comprehension fails the test on its own; that
    # failure *is* the assertion that analyze() let something escape the generator.
    evidence_list = [evidence async for evidence in subject.analyze(context)]
    assert all(isinstance(evidence, AnalyzerEvidence) for evidence in evidence_list)


@pytest.mark.parametrize("subject", _SUBJECTS, ids=_SUBJECT_IDS)
async def test_engine_failure_evidence_does_not_leak_path_or_query(subject: Analyzer) -> None:
    context = _unreachable_context()
    evidence_list = [evidence async for evidence in subject.analyze(context)]
    failures = [evidence for evidence in evidence_list if evidence.kind == "engine.failure"]

    for failure in failures:
        serialized = json.dumps(failure.fields)
        leaked = _LEAKED_PATH_OR_QUERY_RE.search(serialized)
        assert leaked is None, (
            f"{subject.id} leaked path/query detail beyond the bare unreachable host: "
            f"{serialized!r}"
        )


@pytest.mark.parametrize("subject", _SUBJECTS, ids=_SUBJECT_IDS)
async def test_evidence_round_trips_through_model_validate(subject: Analyzer) -> None:
    context = _unreachable_context()
    evidence_list = [evidence async for evidence in subject.analyze(context)]

    for evidence in evidence_list:
        restored = AnalyzerEvidence.model_validate(evidence.model_dump())
        assert restored == evidence


@pytest.mark.skip(
    reason=(
        "Both registered first-party adapters (yt-dlp, streamlink) delegate to blocking "
        "third-party network I/O via asyncio.to_thread, with no adapter-agnostic hook to "
        "force a hang. The unreachable-host fixture the other checks in this file use "
        "fails at DNS resolution in well under a second (measured), so any wait_for() "
        "timeout short enough to keep this suite fast would never actually fire - the "
        "check would silently test nothing rather than exercise cancellation. Forcing a "
        "genuine hang would require either a live slow endpoint (network-dependent, "
        "flaky) or per-adapter internal mocking (not generic across adapters, and the "
        "declarative-rule analyzer has no network hook at all with an empty rule set). "
        "Skipped per MT-113 guidance to prefer an explicit skip over a flaky or vacuous "
        "check."
    )
)
@pytest.mark.parametrize("subject", _SUBJECTS, ids=_SUBJECT_IDS)
async def test_analyze_responds_to_cancellation(subject: Analyzer) -> None:
    context = _unreachable_context()
    iterator = subject.analyze(context).__aiter__()
    try:
        await asyncio.wait_for(anext(iterator, None), timeout=5.0)
    except TimeoutError:
        pytest.fail(f"{subject.id}.analyze() did not respond within the timeout bound")
