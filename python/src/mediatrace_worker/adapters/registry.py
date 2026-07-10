from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


class FirstPartyAdapter(Protocol):
    @property
    def adapter_id(self) -> str: ...

    @property
    def host_patterns(self) -> tuple[str, ...]: ...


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
