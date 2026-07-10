from __future__ import annotations

import asyncio
import os

# Must be set before yt_dlp can be imported by any adapter.
os.environ["YTDLP_NO_PLUGINS"] = "1"
for _name in (
    "PYTHONPATH",
    "PYTHONHOME",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "REQUESTS_CA_BUNDLE",
):
    os.environ.pop(_name, None)

from mediatrace_worker.bootstrap import run_worker  # noqa: E402


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
