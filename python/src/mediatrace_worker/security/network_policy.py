from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit


class NetworkTargetRejected(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ResolvedTarget:
    url: str
    host: str
    addresses: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NetworkTargetPolicy:
    approved_hosts: frozenset[str] = frozenset()
    allow_private_network: bool = False
    require_approved_host: bool = True

    async def validate_url(self, url: str) -> ResolvedTarget:
        parts = urlsplit(url)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            raise NetworkTargetRejected("only absolute HTTP/HTTPS URLs are allowed")
        if parts.username is not None or parts.password is not None:
            raise NetworkTargetRejected("URL userinfo is not allowed")
        host = parts.hostname.rstrip(".").casefold()
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
            raise NetworkTargetRejected("localhost is blocked")
        normalized_approved_hosts = {item.rstrip(".").casefold() for item in self.approved_hosts}
        if self.require_approved_host and host not in normalized_approved_hosts:
            raise NetworkTargetRejected("host is not approved for this operation")
        addresses = await asyncio.to_thread(
            _resolve_addresses, host, parts.port or (443 if parts.scheme == "https" else 80)
        )
        if not addresses:
            raise NetworkTargetRejected("host did not resolve")
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if _is_non_public(ip) and not self.allow_private_network:
                raise NetworkTargetRejected(f"non-public target is blocked: {address}")
        return ResolvedTarget(url=url, host=host, addresses=addresses)


def _resolve_addresses(host: str, port: int) -> tuple[str, ...]:
    return tuple(
        sorted(
            {str(item[4][0]) for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
        )
    )


def _is_non_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        not ip.is_global
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    )
