from __future__ import annotations

import os
from io import BytesIO

from mediatrace_worker.core.capabilities import detect_python_capabilities
from mediatrace_worker.core.inventory import installed_versions, inventory_sha256
from mediatrace_worker.protocol.framing import FrameReader


async def run_offline_self_test() -> dict[str, object]:
    payload = (
        b'{"protocol":"1.0","kind":"request","id":"self","method":"worker.health","params":{}}'
    )
    framed = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload
    framing_ok = await FrameReader(BytesIO(framed)).read() is not None
    inventory = installed_versions()
    no_external_ytdlp_plugins = os.environ.get("YTDLP_NO_PLUGINS") == "1"
    return {
        "framing": framing_ok,
        "capabilities": list(detect_python_capabilities()),
        "packageMetadataSha256": inventory_sha256(inventory),
        "missingPackages": [name for name, version in inventory.items() if version == "missing"],
        "ytDlpExternalPluginsDisabled": no_external_ytdlp_plugins,
        "externalPythonPluginsEnabled": False,
        "denoEnabled": False,
    }
