from __future__ import annotations

from pathlib import Path
from typing import Any


def secure_persistent_context_options(
    *, profile_path: Path, headed: bool, browser_env: dict[str, str]
) -> dict[str, Any]:
    if not profile_path.is_absolute():
        raise ValueError("profile_path must be absolute")
    forbidden = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "PYTHONPATH", "PYTHONHOME"}
    if forbidden.intersection(key.upper() for key in browser_env):
        raise ValueError("browser environment contains forbidden ambient settings")
    return {
        "user_data_dir": str(profile_path),
        "headless": not headed,
        "accept_downloads": False,
        "chromium_sandbox": True,
        "ignore_https_errors": False,
        "bypass_csp": False,
        "service_workers": "block",
        "env": dict(browser_env),
    }


FORBIDDEN_CHROMIUM_ARGUMENTS = frozenset(
    {
        "--no-sandbox",
        "--remote-debugging-port",
        "--remote-debugging-address",
        "--disable-web-security",
    }
)
