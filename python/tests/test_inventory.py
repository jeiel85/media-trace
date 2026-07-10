from __future__ import annotations

from mediatrace_worker.core.inventory import inventory_sha256


def test_inventory_hash_is_order_independent() -> None:
    assert inventory_sha256({"b": "2", "a": "1"}) == inventory_sha256({"a": "1", "b": "2"})
