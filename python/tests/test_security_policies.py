from __future__ import annotations

from pathlib import Path

import pytest

import mediatrace_worker.security.network_policy as network_policy_module
from mediatrace_worker.browser.security_defaults import secure_persistent_context_options
from mediatrace_worker.security.network_policy import NetworkTargetPolicy, NetworkTargetRejected
from mediatrace_worker.tooling.ffmpeg_policy import (
    build_protocol_whitelist,
    validate_manifest_reference,
)


def _resolve_loopback(_host: str, _port: int) -> tuple[str, ...]:
    return ("127.0.0.1",)


def _resolve_public(_host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def test_browser_defaults_are_fail_closed(tmp_path: Path) -> None:
    options = secure_persistent_context_options(
        profile_path=tmp_path.resolve(), headed=True, browser_env={"SYSTEMROOT": "C:/Windows"}
    )
    assert (
        options["accept_downloads"] is False
        and options["chromium_sandbox"] is True
        and options["service_workers"] == "block"
    )


def test_ffmpeg_protocol_policy_rejects_dangerous_references() -> None:
    for value in (
        "file:///c:/secret.txt",
        "concat:https://a|https://b",
        "data:text/plain,x",
        "smb://host/share",
    ):
        with pytest.raises(ValueError):
            validate_manifest_reference(value)
    assert build_protocol_whitelist(["https", "tcp", "tls"]) == "https,tcp,tls"


@pytest.mark.asyncio
async def test_network_policy_rejects_literal_loopback() -> None:
    with pytest.raises(NetworkTargetRejected):
        await NetworkTargetPolicy().validate_url("http://127.0.0.1/video.mp4")


def test_browser_defaults_reject_lowercase_proxy_environment(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        secure_persistent_context_options(
            profile_path=tmp_path.resolve(), headed=False, browser_env={"http_proxy": "x"}
        )


@pytest.mark.asyncio
async def test_approved_host_cannot_bypass_non_public_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_loopback)
    policy = NetworkTargetPolicy(approved_hosts=frozenset({"trusted.example"}))
    with pytest.raises(NetworkTargetRejected):
        await policy.validate_url("https://trusted.example/video.mp4")


@pytest.mark.asyncio
async def test_public_approved_host_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(network_policy_module, "_resolve_addresses", _resolve_public)
    policy = NetworkTargetPolicy(approved_hosts=frozenset({"media.example"}))
    target = await policy.validate_url("https://media.example/video.mp4")
    assert target.addresses == ("93.184.216.34",)


@pytest.mark.asyncio
async def test_network_policy_rejects_userinfo_before_resolution() -> None:
    policy = NetworkTargetPolicy(approved_hosts=frozenset({"media.example"}))
    with pytest.raises(NetworkTargetRejected):
        await policy.validate_url("https://user:pass@media.example/video.mp4")
