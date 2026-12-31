"""Validación de URLs remotas: rechaza destinos locales/privados (SSRF).

La usan el visor (aiohttp y redirecciones), descargas de posts/perfiles, el cliente de
medios síncrono de curl_cffi y la validación de URLs embebidas en listas HLS.

Límite conocido (DNS pinning): `safe_remote_url` resuelve el nombre antes de que el
cliente abra la conexión, pero no fija esa IP en el socket. Un DNS con rebinding entre
la resolución y el connect (TOCTOU) sigue siendo posible; resolverlo requiere conexión
por IP fijada o un resolver propio. Las respuestas negativas se cachean 5 minutos.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import ipaddress
import re
import socket
import time
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

_IP_CACHE: dict[str, tuple[bool, float]] = {}
_IP_CACHE_TTL = 300.0
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_HLS_URI_ATTR = re.compile(r"""URI=(?:"([^"]+)"|'([^']+)'|([^,\s]+))""")
# Discord (`/api/webhooks/<id>/<token>`) and Slack (`/services/<team>/<bot>/<token>`)
# carry the webhook secret in the last path segment.
_WEBHOOK_PATH_RE = re.compile(
    r"^(/api(?:/v\d+)?/webhooks/\d+|/services/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+)/[^/]+(/.*)?$"
)
_WEBHOOK_URL_TEXT_RE = re.compile(
    r"(?i)(https?://[^\s\"'<>]*(?:/api(?:/v\d+)?/webhooks/\d+|"
    r"/services/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+))/[A-Za-z0-9._~-]+"
)


def redact_webhook_path(path: str) -> str:
    """Redacta el token secreto de las rutas de webhook Discord/Slack."""
    return _WEBHOOK_PATH_RE.sub(r"\1/[redacted]\2", path or "")


def redact_webhook_tokens(text: str) -> str:
    """Redacta URLs de webhook incrustadas en un texto libre (logs/diagnóstico)."""
    return _WEBHOOK_URL_TEXT_RE.sub(r"\1/[redacted]", str(text))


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
    path = redact_webhook_path(pu.path or "")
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


class UnsafeRemoteUrl(ValueError):
    """URL remota rechazada por la validación SSRF o por exceso de redirecciones."""


def url_literal_allowed(url: str) -> bool:
    """Comprobación síncrona sin DNS: esquema http(s) y host no local ni IP privada literal.

    Útil para validar listas antes de servirlas a otro proceso (mpv/reproductor) cuando
    no se puede esperar a `safe_remote_url`; no resuelve nombres, así que no sustituye
    a la validación asíncrona de cada descarga.
    """
    try:
        pu = urlsplit(str(url or "").strip())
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
        return "." in host


@asynccontextmanager
async def safe_aiohttp_get(session, url: str, *, validate=None, max_redirects: int = 6, **kwargs):
    """GET con aiohttp validando la URL inicial y cada `Location` de redirección.

    Fuerza `allow_redirects=False` para que aiohttp no salte a una IP privada por su
    cuenta. `validate` permite a cada módulo pasar su `safe_remote_url` (y conservar los
    monkeypatches de tests). Límite: la IP resuelta no se fija en la conexión; ver el
    docstring del módulo sobre DNS rebinding/TOCTOU.
    """
    check = validate or safe_remote_url
    kwargs = dict(kwargs)
    kwargs.pop("allow_redirects", None)
    current = url
    for hop in range(max_redirects + 1):
        if not await check(current):
            raise UnsafeRemoteUrl(current)
        async with session.get(current, allow_redirects=False, **kwargs) as resp:
            status = int(getattr(resp, "status", 0) or 0)
            if status not in _REDIRECT_STATUSES:
                yield resp
                return
            headers = getattr(resp, "headers", None) or {}
            location = headers.get("Location") or headers.get("location")
            if not location:
                yield resp
                return
            if hop >= max_redirects:
                raise UnsafeRemoteUrl("demasiadas redirecciones")
            current = urljoin(current, str(location))


async def safe_browser_get(browser, url: str, *, validate=None, max_redirects: int = 6, **kwargs):
    """GET con la sesión de navegador (curl_cffi) validando cada salto de redirección."""
    check = validate or safe_remote_url
    kwargs = dict(kwargs)
    kwargs.pop("allow_redirects", None)
    current = url
    for hop in range(max_redirects + 1):
        if not await check(current):
            raise UnsafeRemoteUrl(current)
        try:
            resp = await browser.get(current, allow_redirects=False, **kwargs)
        except TypeError as exc:
            # Compatibilidad con dobles de prueba que no aceptan el kwarg; curl_cffi real sí.
            if "allow_redirects" not in str(exc):
                raise
            resp = await browser.get(current, **kwargs)
        status = int(getattr(resp, "status_code", 0) or 0)
        if status not in _REDIRECT_STATUSES:
            return resp
        headers = getattr(resp, "headers", None) or {}
        location = headers.get("Location") or headers.get("location")
        if not location:
            return resp
        if hop >= max_redirects:
            raise UnsafeRemoteUrl("demasiadas redirecciones")
        current = urljoin(current, str(location))


def hls_embedded_urls(text: str, base_url: str) -> list[str]:
    """URLs absolutas extraídas de una lista HLS: segmentos, variantes y URI= de claves/map."""
    urls: list[str] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-MOUFLON:URI:"):
            uri = line[len("#EXT-X-MOUFLON:URI:"):].strip()
            if uri:
                urls.append(urljoin(base_url, uri))
            continue
        if line.startswith("#"):
            for match in _HLS_URI_ATTR.finditer(line):
                uri = (match.group(1) or match.group(2) or match.group(3) or "").strip()
                if uri:
                    urls.append(urljoin(base_url, uri))
            continue
        urls.append(urljoin(base_url, line))
    return urls


async def hls_playlist_urls_allowed(text: str, base_url: str, *, validate=None) -> bool:
    """True si todas las URLs embebidas en la lista HLS apuntan a destinos públicos."""
    check = validate or safe_remote_url
    for url in hls_embedded_urls(text, base_url):
        if not await check(url):
            return False
    return True


# DASH manifests are handled here too (not only HLS): ffmpeg can fetch BaseURL and
# SegmentTemplate/SegmentList/SegmentURL URLs, which must not point at local/private hosts.
# ffmpeg resolves DASH element/attribute names case-insensitively (av_strcasecmp),
# so validation compares lowercased names too and never sees fewer URLs than ffmpeg.
_DASH_URL_ATTR_NAMES = frozenset({
    "media", "initialization", "sourceurl", "baseurl", "href",
})
# Hard limits against resource exhaustion from hostile MPDs: nested BaseURLs can
# otherwise multiply the base list exponentially, and deeply nested XML can hit
# Python's recursion limit. Exceeding either limit fails closed (returns None).
_DASH_MAX_DEPTH = 64
_DASH_MAX_URLS = 10_000
# External DTDs and entity declarations are rejected; a bare <!DOCTYPE> without
# entities/external subset is harmless and accepted so valid MPDs are not dropped.
_DASH_EXTERNAL_DTD_RE = re.compile(r"<!DOCTYPE\b[^>\[]*(?:SYSTEM|PUBLIC)\b")
_MPD_ROOT_TAG_RE = re.compile(r"<(?:[A-Za-z_][\w.-]*:)?mpd(?=[\s/>])", re.IGNORECASE)


def looks_like_dash_manifest(text: str) -> bool:
    """True si el cuerpo es un manifiesto DASH (MPD XML), mirando el contenido real.

    Se parsea el XML para reconocer raíces con prefijo de namespace o precedidas de
    comentarios/declaración y se compara el nombre sin distinguir mayúsculas, igual
    que ffmpeg (`<MPD`, `dash:profile`). Si no parsea pero contiene una etiqueta
    `<mpd`/`<MPD` (con o sin prefijo), o menciona `dash:profile`, devuelve True para
    que el llamador lo valide y lo rechace (fail closed).
    """
    raw = str(text or "")
    if "dash:profile" in raw.lower():
        return True
    stripped = raw.lstrip("\ufeff \t\r\n")
    if not stripped.startswith("<"):
        return False
    try:
        root = ET.fromstring(stripped)
    except ET.ParseError:
        return bool(_MPD_ROOT_TAG_RE.search(raw))
    if not isinstance(root.tag, str):
        return False
    return root.tag.rsplit("}", 1)[-1].lower() == "mpd"


def _dash_local_name(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _dash_url_attr_values(elem) -> list[str]:
    """Valores de atributos de URL DASH (`media`, `initialization`, `sourceURL`, `href`...).

    Compara el nombre local del atributo sin distinguir mayúsculas ni el prefijo de
    namespace (`xlink:href` o `{http://www.w3.org/1999/xlink}href`).
    """
    values: list[str] = []
    for key, val in elem.attrib.items():
        if not isinstance(key, str) or not isinstance(val, str):
            continue
        local = key.rsplit("}", 1)[-1]
        if ":" in local:
            local = local.rsplit(":", 1)[-1]
        if local.lower() not in _DASH_URL_ATTR_NAMES:
            continue
        value = val.strip()
        if value:
            values.append(value)
    return values


def dash_manifest_urls(text: str, base_url: str) -> list[str] | None:
    """URLs de un manifiesto DASH: `<BaseURL>`, atributos media/initialization/sourceURL y xlink:href.

    Devuelve None si el XML no se puede parsear (se rechaza un MPD mal formado en vez
    de confiar en que ffmpeg lo interprete), si declara entidades o un DTD externo,
    o si supera los topes anti-DoS: profundidad > 64 elementos o más de 10 000 URLs
    distintas (se falla cerrado en vez de truncar en silencio). Las relativas se
    resuelven respetando la jerarquía de `<BaseURL>`
    (MPD -> Period -> AdaptationSet -> Representation -> elementos de segmento).
    """
    raw = str(text or "")
    # Check the whole document, not a prefix: ElementTree parses all of it, so a
    # DTD/entity hidden after a large comment/header would otherwise be expanded.
    upper = raw.upper()
    if "<!ENTITY" in upper or _DASH_EXTERNAL_DTD_RE.search(upper):
        return None  # sin entidades ni DTD externo en un manifiesto externo
    try:
        root = ET.fromstring(raw)
    except (ET.ParseError, RecursionError):
        return None
    urls: list[str] = []
    seen_urls: set[str] = set()

    def add_url(url: str) -> bool:
        if url in seen_urls:
            return True
        if len(seen_urls) >= _DASH_MAX_URLS:
            return False
        seen_urls.add(url)
        urls.append(url)
        return True

    # Iterative walk (explicit stack) so deeply nested XML cannot raise RecursionError.
    stack: list[tuple[object, tuple[str, ...], int]] = [(root, (base_url,), 0)]
    while stack:
        elem, bases, depth = stack.pop()
        if depth > _DASH_MAX_DEPTH:
            return None
        child_bases: list[str] = []
        seen_child_bases: set[str] = set()
        for child in elem:
            if _dash_local_name(child.tag).lower() != "baseurl":
                continue
            child_text = (child.text or "").strip()
            if not child_text:
                continue
            for base in bases:
                resolved = urljoin(base, child_text)
                if not add_url(resolved):
                    return None
                if resolved not in seen_child_bases:
                    seen_child_bases.add(resolved)
                    child_bases.append(resolved)
        for value in _dash_url_attr_values(elem):
            for base in bases:
                if not add_url(urljoin(base, value)):
                    return None
        scope_bases = tuple(child_bases) or bases
        children = [
            child for child in elem
            if _dash_local_name(child.tag).lower() != "baseurl"
        ]
        for child in reversed(children):
            stack.append((child, scope_bases, depth + 1))
    return urls


async def dash_manifest_urls_allowed(text: str, base_url: str, *, validate=None) -> bool:
    """True si todas las URLs embebidas en el manifiesto DASH son públicas."""
    check = validate or safe_remote_url
    urls = dash_manifest_urls(text, base_url)
    if urls is None:
        return False
    for url in urls:
        if not await check(url):
            return False
    return True
