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


def redact_url(url: str) -> str:
    """URL segura para logs: sin usuario, contraseña, query ni fragmento."""
    raw = str(url or "").strip()
    try:
        pu = urlsplit(raw)
    except ValueError:
        return "<url>"
    if not pu.scheme or not pu.netloc:
        return raw.split("?", 1)[0].split("#", 1)[0][:120] or "<url>"
    host = pu.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = f":{pu.port}" if pu.port else ""
    except ValueError:
        port = ""
    path = pu.path or ""
    if len(path) > 80:
        path = path[:77] + "..."
    return f"{pu.scheme}://{host}{port}{path}"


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
    # Solo se cachean respuestas negativas: un permiso positivo cacheado permitía DNS
    # rebinding durante la ventana del TTL (resolver a IP pública y luego a 127.0.0.1).
    now = time.monotonic()
    cached = _IP_CACHE.get(host)
    if cached and not cached[0] and now - cached[1] < _IP_CACHE_TTL:
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, pu.port or (443 if pu.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
        ok = bool(infos) and all(ip_is_global(info[4][0]) for info in infos)
    except (OSError, UnicodeError):
        ok = False
    if len(_IP_CACHE) > 512:
        _IP_CACHE.clear()
    if not ok:
        _IP_CACHE[host] = (False, now)
    return ok
