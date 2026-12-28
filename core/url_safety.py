"""Validación de URLs remotas: rechaza destinos locales/privados (SSRF).

La usan el visor (aiohttp y redirecciones) y el cliente de medios síncrono de curl_cffi.
La resolución DNS se cachea 5 minutos.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from urllib.parse import urlsplit

_IP_CACHE: dict[str, tuple[bool, float]] = {}
_IP_CACHE_TTL = 300.0


def ip_is_global(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(str(addr).split("%", 1)[0])
    except ValueError:
        return False
    try:
        return ip.is_global
    except ValueError:
        return False


async def safe_remote_url(url: str) -> bool:
    """True solo si la URL es http(s) y apunta a un destino público."""
    try:
        pu = urlsplit(url)
    except ValueError:
        return False
    if pu.scheme not in ("http", "https") or not pu.hostname:
        return False
    host = pu.hostname.lower().rstrip(".")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(
        (".local", ".internal", ".home.arpa", ".localhost")
    ):
        return False
    try:
        ipaddress.ip_address(host)
        return ip_is_global(host)
    except ValueError:
        pass
    if "." not in host:
        return False
    now = time.monotonic()
    cached = _IP_CACHE.get(host)
    if cached and now - cached[1] < _IP_CACHE_TTL:
        return cached[0]
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, pu.port or (443 if pu.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
        ok = bool(infos) and all(ip_is_global(info[4][0]) for info in infos)
    except (OSError, UnicodeError):
        ok = False
    if len(_IP_CACHE) > 512:
        _IP_CACHE.clear()
    _IP_CACHE[host] = (ok, now)
    return ok
