from __future__ import annotations

import os

os.environ["YTDLP_NO_PLUGINS"] = "1"
for name in (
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
    os.environ.pop(name, None)
