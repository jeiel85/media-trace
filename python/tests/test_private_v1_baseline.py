from __future__ import annotations

import pytest

from mediatrace_worker.adapters.registry import AdapterRegistry
from mediatrace_worker.core.self_test import run_offline_self_test


@pytest.mark.asyncio
async def test_self_test_reports_private_v1_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("YTDLP_NO_PLUGINS", "1")
    result = await run_offline_self_test()
    assert result["ytDlpExternalPluginsDisabled"] is True
    assert result["externalPythonPluginsEnabled"] is False
    assert result["denoEnabled"] is False


def test_adapter_registry_rejects_duplicate_ids() -> None:
    class Adapter:
        adapter_id = "same"
        host_patterns: tuple[str, ...] = ()

    with pytest.raises(ValueError, match="duplicate"):
        AdapterRegistry.create([Adapter(), Adapter()])
