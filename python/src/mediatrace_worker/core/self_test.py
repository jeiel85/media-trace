from __future__ import annotations

import os
from io import BytesIO

from mediatrace_worker.core.capabilities import detect_python_capabilities
from mediatrace_worker.core.inventory import installed_versions, inventory_sha256
from mediatrace_worker.protocol.framing import FrameReader


def _yt_dlp_plugin_inventory() -> tuple[bool, int]:
    """Actually enumerate yt-dlp's loaded plugin classes rather than trusting the env flag.

    ``YTDLP_NO_PLUGINS=1`` only short-circuits yt-dlp's own plugin loader; this
    inspects ``yt_dlp.plugins.plugin_specs`` after forcing plugin discovery to run,
    so a future yt-dlp release or misconfiguration that ignores the env var is
    still caught instead of silently trusted.
    """
    import yt_dlp.plugins as yt_dlp_plugins

    yt_dlp_plugins.load_all_plugins()
    # yt-dlp ships no type stubs and plugin_specs is an undocumented internal
    # registry (module-level Indirect(dict[str, PluginSpec])); there is no
    # public, typed API for asserting zero loaded plugins.
    specs = yt_dlp_plugins.plugin_specs.value  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue, reportUnknownVariableType]
    loaded = sum(len(spec.plugin_destination.value) for spec in specs.values())  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType, reportUnknownArgumentType]
    return loaded == 0, loaded


async def run_offline_self_test() -> dict[str, object]:
    payload = (
        b'{"protocol":"1.0","kind":"request","id":"self","method":"worker.health","params":{}}'
    )
    framed = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload
    framing_ok = await FrameReader(BytesIO(framed)).read() is not None
    inventory = installed_versions()
    no_external_ytdlp_plugins_env = os.environ.get("YTDLP_NO_PLUGINS") == "1"
    plugins_verified_empty, loaded_plugin_count = _yt_dlp_plugin_inventory()
    return {
        "framing": framing_ok,
        "capabilities": list(detect_python_capabilities()),
        "packageMetadataSha256": inventory_sha256(inventory),
        "missingPackages": [name for name, version in inventory.items() if version == "missing"],
        "ytDlpExternalPluginsDisabled": no_external_ytdlp_plugins_env and plugins_verified_empty,
        "ytDlpLoadedPluginCount": loaded_plugin_count,
        "externalPythonPluginsEnabled": False,
        "denoEnabled": False,
    }
