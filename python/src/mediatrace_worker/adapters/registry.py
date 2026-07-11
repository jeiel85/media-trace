from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from mediatrace_worker.security.network_policy import NetworkTargetPolicy


class FirstPartyAdapter(Protocol):
    @property
    def adapter_id(self) -> str: ...

    @property
    def host_patterns(self) -> tuple[str, ...]: ...

    @property
    def priority(self) -> int: ...


@dataclass(frozen=True, slots=True)
class AdapterRegistry:
    adapters: tuple[FirstPartyAdapter, ...]

    @classmethod
    def create(cls, adapters: Iterable[FirstPartyAdapter]) -> AdapterRegistry:
        ordered = tuple(sorted(adapters, key=lambda item: item.adapter_id.casefold()))
        ids = [item.adapter_id.casefold() for item in ordered]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate first-party adapter ID")
        return cls(ordered)

    def get(self, adapter_id: str) -> FirstPartyAdapter | None:
        lower = adapter_id.casefold()
        for adapter in self.adapters:
            if adapter.adapter_id.casefold() == lower:
                return adapter
        return None

    def for_url(self, url: str) -> list[FirstPartyAdapter]:
        matches: list[FirstPartyAdapter] = []
        for adapter in self.adapters:
            for pattern in adapter.host_patterns:
                if pattern in url:
                    matches.append(adapter)
                    break
        # FR-090 (01-requirements.md): selection is by host/pattern, capability and
        # priority - highest priority first. list.sort() is stable, so ties keep the
        # registry's deterministic casefolded-adapter_id order already reflected in
        # the order matches were appended above.
        matches.sort(key=lambda item: item.priority, reverse=True)
        return matches


def create_default_registry(policy: NetworkTargetPolicy) -> AdapterRegistry:
    from mediatrace_worker.adapters.streamlink import StreamlinkAdapter
    from mediatrace_worker.adapters.ytdlp import YtDlpAdapter

    return AdapterRegistry.create([YtDlpAdapter(policy), StreamlinkAdapter(policy)])
