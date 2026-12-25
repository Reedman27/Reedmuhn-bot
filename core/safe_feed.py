# SPDX-License-Identifier: AGPL-3.0-or-later
"""Outbound requests to addresses other people choose (RSS feeds, a server's AI
provider) without letting them reach this machine or its private network.

Two layers. ``public_host_problem`` refuses obviously private URLs up front.
``public_connector`` checks the address actually being connected to, whatever
the URL looked like, so no spelling of a host can get around it.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import aiohttp
from yarl import URL

MAX_FEED_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3


_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_PRIVATE_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


def is_public_address(address) -> bool:
    """Whether an IP is on the public internet. An IPv6 address that only wraps
    an IPv4 one is judged by the IPv4 address it leads to."""
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner is None and ip in _NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            ip = inner
    return ip.is_global and not ip.is_multicast


def normalized_host(url: str) -> str:
    """The host aiohttp will really connect to. It turns look-alike characters
    into plain ones, so "http://\uff11\uff12\uff17.0.0.1" means 127.0.0.1: checks
    must look at this, not at the text as typed. Raises ValueError."""
    host = (URL(url).host or "").rstrip(".").lower()
    if not host:
        raise ValueError("The URL has no host")
    return host


def is_private_host(host: str) -> bool:
    """For a host from ``normalized_host``. A name can still *resolve* to a
    private address; ``public_connector`` catches that."""
    if host == "localhost" or host.endswith(_PRIVATE_SUFFIXES):
        return True
    try:
        return not is_public_address(host)
    except ValueError:
        return False


def _public_socket(addr_info) -> socket.socket:
    family, kind, proto, _name, sockaddr = addr_info
    if not is_public_address(sockaddr[0]):
        raise OSError("Refused to connect to a non-public address")
    return socket.socket(family=family, type=kind, proto=proto)


def public_connector() -> aiohttp.TCPConnector:
    """A connector that can only reach public addresses. The resolver isn't
    asked about literal IPs, so the socket itself is checked as well."""
    return aiohttp.TCPConnector(resolver=PublicOnlyResolver(), use_dns_cache=False, socket_factory=_public_socket)


def validate_feed_url(raw_url: str) -> str:
    """Validate URL syntax and obvious unsafe hosts before making a request.

    DNS results are checked again by PublicOnlyResolver at connection time,
    which prevents a hostname from resolving to loopback, private, link-local,
    multicast, reserved, or otherwise non-global addresses.
    """
    value = (raw_url or "").strip()
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Invalid feed URL") from exc
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("Feed URL must use http:// or https://")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Feed URLs must not contain credentials")
    expected_port = 80 if parts.scheme.lower() == "http" else 443
    if port is not None and port != expected_port:
        raise ValueError("Feed URL must use the standard port for its scheme")
    if is_private_host(normalized_host(value)) or parts.hostname.lower() == "localhost.localdomain":
        raise ValueError("Feed host must be publicly reachable")
    return value


class PublicOnlyResolver(aiohttp.abc.AbstractResolver):
    """Resolve only globally routable addresses, checking the actual result."""

    async def resolve(self, host, port=0, family=socket.AF_INET):
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            loop = asyncio.get_running_loop()
            infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM, family=family)
            addresses = []
            seen = set()
            for fam, _type, proto, _canonname, sockaddr in infos:
                if not is_public_address(sockaddr[0]):
                    raise OSError("Feed hostname resolved to a non-public address")
                key = (fam, sockaddr[0])
                if key in seen:
                    continue
                seen.add(key)
                addresses.append({"hostname": host, "host": sockaddr[0], "port": port,
                                  "family": fam, "proto": proto, "flags": socket.AI_NUMERICHOST})
            if not addresses:
                raise OSError("Feed hostname did not resolve to a public address")
            return addresses
        if not is_public_address(literal):
            raise OSError("Feed host must be publicly reachable")
        fam = socket.AF_INET6 if literal.version == 6 else socket.AF_INET
        return [{"hostname": host, "host": str(literal), "port": port,
                 "family": fam, "proto": 0, "flags": socket.AI_NUMERICHOST}]

    async def close(self):
        return None


async def fetch_feed_bytes(raw_url: str) -> bytes:
    """Fetch a bounded feed document with validated, manually followed redirects."""
    url = validate_feed_url(raw_url)
    timeout = aiohttp.ClientTimeout(total=15, connect=5, sock_read=10)
    async with aiohttp.ClientSession(connector=public_connector(), timeout=timeout, trust_env=False) as session:
        for redirect_count in range(MAX_REDIRECTS + 1):
            url = validate_feed_url(url)
            async with session.get(url, allow_redirects=False, headers={"User-Agent": "ReedMuhnBot-FeedReader/1.0"}) as response:
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location")
                    if not location or redirect_count >= MAX_REDIRECTS:
                        raise ValueError("Feed redirected too many times or without a location")
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                length = response.headers.get("Content-Length")
                if length:
                    try:
                        if int(length) > MAX_FEED_BYTES:
                            raise ValueError("Feed response is too large")
                    except ValueError as exc:
                        if str(exc) == "Feed response is too large":
                            raise
                        raise ValueError("Invalid feed response length") from exc
                chunks = []
                size = 0
                async for chunk in response.content.iter_chunked(65536):
                    size += len(chunk)
                    if size > MAX_FEED_BYTES:
                        raise ValueError("Feed response is too large")
                    chunks.append(chunk)
                return b"".join(chunks)
    raise ValueError("Feed redirect limit exceeded")
