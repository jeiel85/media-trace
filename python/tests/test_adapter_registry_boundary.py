from __future__ import annotations

import inspect

from mediatrace_worker.adapters import registry as registry_module
from mediatrace_worker.adapters.registry import create_default_registry
from mediatrace_worker.security.network_policy import NetworkTargetPolicy

# MT-112 (15-implementation-backlog.md): "Disable external plugin discovery and
# dynamic installation". Mirrors core/self_test.py's _yt_dlp_plugin_inventory idiom -
# prove the absence rather than trust that the registry was never wired up for
# dynamic discovery.
_FORBIDDEN_SOURCE_SUBSTRINGS: tuple[str, ...] = (
    "importlib",
    "pkgutil",
    "entry_points",
    "os.walk",
    "os.scandir",
    "os.listdir",
    "glob(",
)


class TestNoDynamicDiscovery:
    def test_registry_module_source_contains_no_dynamic_discovery_calls(self) -> None:
        source = inspect.getsource(registry_module)
        for forbidden in _FORBIDDEN_SOURCE_SUBSTRINGS:
            assert forbidden not in source, f"registry.py must not reference {forbidden!r}"

    def test_create_default_registry_source_contains_no_dynamic_discovery_calls(self) -> None:
        source = inspect.getsource(create_default_registry)
        for forbidden in _FORBIDDEN_SOURCE_SUBSTRINGS:
            assert forbidden not in source, f"create_default_registry must not use {forbidden!r}"


class TestDeterministicRegistry:
    def test_create_default_registry_twice_yields_identical_adapter_ids(self) -> None:
        first = create_default_registry(NetworkTargetPolicy())
        second = create_default_registry(NetworkTargetPolicy())

        first_ids = tuple(adapter.adapter_id for adapter in first.adapters)
        second_ids = tuple(adapter.adapter_id for adapter in second.adapters)

        assert first_ids == second_ids
        assert first_ids == ("streamlink", "yt-dlp")
