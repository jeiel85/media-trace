from __future__ import annotations

from mediatrace_worker.adapters.base import BaseAnalyzerAdapter
from mediatrace_worker.adapters.registry import AdapterRegistry

DEFAULT_ENGINE_PRIORITY: tuple[str, ...] = ("yt-dlp", "streamlink")


def build_extractor_chain(registry: AdapterRegistry) -> list[BaseAnalyzerAdapter]:
    """Order registered adapters into the primary/fallback extractor chain.

    yt-dlp runs first as the primary extractor; Streamlink (and any future
    first-party adapter) runs after it regardless of yt-dlp's outcome, so
    each engine's evidence and provenance are independently preserved for
    GOAL 7 fusion. Adapters outside DEFAULT_ENGINE_PRIORITY keep the
    registry's deterministic (casefolded-ID) order and run last.

    Only adapters that are actually runnable analyzers (BaseAnalyzerAdapter
    subclasses, i.e. they implement analyze()) are included; a registry entry
    that is merely a FirstPartyAdapter (host-pattern lookup only, no analyze())
    is not something AnalyzerPipeline could ever run and is silently excluded.
    """
    runnable = [a for a in registry.adapters if isinstance(a, BaseAnalyzerAdapter)]
    by_id = {adapter.adapter_id: adapter for adapter in runnable}
    ordered: list[BaseAnalyzerAdapter] = []
    seen: set[str] = set()
    for adapter_id in DEFAULT_ENGINE_PRIORITY:
        adapter = by_id.get(adapter_id)
        if adapter is not None:
            ordered.append(adapter)
            seen.add(adapter_id)
    for adapter in runnable:
        if adapter.adapter_id not in seen:
            ordered.append(adapter)
            seen.add(adapter.adapter_id)
    return ordered
