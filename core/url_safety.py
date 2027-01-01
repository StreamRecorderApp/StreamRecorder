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
from contextlib import asynccontextmanager, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import ipaddress
import os
import re
import secrets
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit

_IP_CACHE: dict[str, tuple[bool, float]] = {}
_IP_CACHE_TTL = 300.0
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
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


class FetchedText(str):
    """Texto descargado que conserva la URL final efectiva tras redirecciones."""

    final_url: str

    def __new__(cls, value: str, final_url: str):
        obj = super().__new__(cls, value)
        obj.final_url = str(final_url)
        return obj


_FINAL_URL_ATTR = "_sr_final_url"


def _remember_final_url(resp, url: str) -> None:
    try:
        setattr(resp, _FINAL_URL_ATTR, str(url))
    except Exception:
        pass


def response_final_url(resp, fallback: str = "") -> str:
    """URL final efectiva de una respuesta tras seguir redirecciones validadas."""
    value = getattr(resp, _FINAL_URL_ATTR, None) or getattr(resp, "url", None)
    return str(value) if value else str(fallback)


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
                _remember_final_url(resp, current)
                yield resp
                return
            headers = getattr(resp, "headers", None) or {}
            location = headers.get("Location") or headers.get("location")
            if not location:
                _remember_final_url(resp, current)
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
            _remember_final_url(resp, current)
            return resp
        headers = getattr(resp, "headers", None) or {}
        location = headers.get("Location") or headers.get("location")
        if not location:
            _remember_final_url(resp, current)
            return resp
        if hop >= max_redirects:
            raise UnsafeRemoteUrl("demasiadas redirecciones")
        current = urljoin(current, str(location))


_MPD_TAG_RE = re.compile(r"<(?:[A-Za-z_][\w.-]*:)?mpd(?=[\s/>])", re.IGNORECASE)


def looks_like_mpd(text: object) -> bool:
    """True si el cuerpo contiene un manifiesto DASH (MPD) en cualquier punto."""
    raw = str(text or "")
    lower = raw.lower()
    if "dash:profile" in lower or "dash+xml" in lower:
        return True
    return bool(_MPD_TAG_RE.search(raw)) or "<mpd" in lower


def is_hls_playlist(text: object) -> bool:
    """Reconoce una lista HLS válida según la política única de P-01/Q-01.

    Solo acepta texto que empiece por `#EXTM3U` (tras BOM o espacios en blanco) y que no
    contenga indicios de manifiesto DASH/MPD; cuerpos HTML, XML, con comentarios delante o
    con `#EXTM3U` a mitad se rechazan. La usan posts, AmateurTV y la API del visor.
    """
    if not isinstance(text, str):
        return False
    if looks_like_mpd(text):
        return False
    return text.lstrip("\ufeff \t\r\n").startswith("#EXTM3U")


def _parse_hls_attr_list(text: str) -> list[tuple[str, str, str]] | None:
    """Lista `[(nombre, valor, token)]` de atributos HLS o None si es inválida/ambigua.

    Respeta comillas (un valor entrecomillado puede contener comas o `URI=`) y rechaza
    atributos duplicados: si una línea trae dos `URI=`, ffmpeg podría usar otro que el
    validado (bypass W-02), así que se rechaza la lista entera (fallo cerrado).
    """
    attrs: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i] in ", \t":
            i += 1
        if i >= n:
            break
        start = i
        j = i
        while j < n and text[j] not in "=,":
            j += 1
        if j >= n or text[j] != "=":
            return None
        name = text[i:j].strip()
        if not name or not re.fullmatch(r"[A-Za-z0-9-]+", name):
            return None
        i = j + 1
        if i < n and text[i] in "\"'":
            quote = text[i]
            i += 1
            val_start = i
            while i < n and text[i] != quote:
                i += 1
            if i >= n:
                return None
            value = text[val_start:i]
            i += 1
        else:
            val_start = i
            while i < n and text[i] != ",":
                i += 1
            value = text[val_start:i].strip()
            if not value:
                return None
        token = text[start:i].strip()
        key = name.upper()
        if key in seen:
            return None
        seen.add(key)
        attrs.append((name, value, token))
        while i < n and text[i] in " \t":
            i += 1
        if i < n:
            if text[i] != ",":
                return None
            i += 1
    return attrs


def _hls_tag_attrs(line: str) -> list[tuple[str, str, str]] | None:
    """Atributos de una línea de tag HLS; [] si no es lista de atributos; None si inválida."""
    if not line.startswith("#EXT-X-") or ":" not in line:
        return []
    if line.startswith("#EXT-X-MOUFLON:URI:"):
        return []
    _, _, rest = line.partition(":")
    if "=" not in rest:
        return []
    return _parse_hls_attr_list(rest)


def _hls_attr(line: str, name: str) -> str | None:
    attrs = _hls_tag_attrs(line)
    if attrs is None:
        return None
    want = name.upper()
    for key, value, _token in attrs:
        if key.upper() == want:
            return value
    return None


def _rewrite_hls_tag_uri_attrs(line: str, transform) -> str | None:
    """Reescribe todos los atributos URI= reales de una línea de tag HLS."""
    if not line.startswith("#EXT-X-") or ":" not in line:
        return line
    if line.startswith("#EXT-X-MOUFLON:URI:"):
        return line
    _, _, rest = line.partition(":")
    if "=" not in rest:
        return line
    attrs = _parse_hls_attr_list(rest)
    if attrs is None:
        return None
    tag = line.partition(":")[0]
    rebuilt: list[str] = []
    for name, value, token in attrs:
        if name.upper() == "URI":
            new_value = transform(value)
            if new_value is None or any(ch in new_value for ch in ('"', "\r", "\n")):
                return None
            rebuilt.append('%s="%s"' % (name, new_value))
        else:
            rebuilt.append(token)
    return tag + ":" + ",".join(rebuilt)


def _hls_line_urls(line: str, base_url: str) -> list[str] | None:
    if line.startswith("#EXT-X-MOUFLON:URI:"):
        uri = line[len("#EXT-X-MOUFLON:URI:"):].strip()
        return [urljoin(base_url, uri)] if uri else []
    if line.startswith("#"):
        attrs = _hls_tag_attrs(line)
        if attrs is None:
            return None
        urls: list[str] = []
        for name, value, _token in attrs:
            if name.upper() == "URI":
                uri = value.strip()
                if uri:
                    urls.append(urljoin(base_url, uri))
        return urls
    return [urljoin(base_url, line)]


def hls_embedded_urls(text: str, base_url: str) -> list[str]:
    """URLs absolutas extraídas de una lista HLS: segmentos, variantes y URI= de claves/map.

    Falla cerrado con `ValueError` si alguna línea de atributos HLS está mal formada (mismo
    criterio que `hls_playlist_urls_allowed`): no se puede validar una lista sin entender
    todas sus etiquetas, y omitir la línea dejaría pasar su URI a ffmpeg sin comprobar.
    """
    urls: list[str] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        found = _hls_line_urls(line, base_url)
        if found is None:
            raise ValueError("atributos HLS inválidos")
        urls.extend(found)
    return urls


def rewrite_hls_playlist_urls(text: str, base_url: str) -> str:
    """Devuelve la lista HLS con todas sus URI resueltas a absolutas contra base_url.

    Se usa para entregar a ffmpeg una copia local exacta de una lista ya validada: así
    ffmpeg no resuelve rutas relativas por su cuenta ni puede releer el manifiesto remoto
    (ventana TOCTOU). Todas las URI resultantes deben pasar antes por
    `hls_playlist_urls_allowed`.
    """
    def _absolute(value: str) -> str:
        return urljoin(base_url, value.strip())

    # ffmpeg exige que la lista empiece exactamente por #EXTM3U: se valida tolerando
    # BOM/espacios/líneas en blanco iniciales, pero la copia reescrita los elimina.
    normalized = str(text or "").lstrip("\ufeff \t\r\n")
    out: list[str] = []
    for raw in normalized.splitlines():
        line = raw.strip()
        bom = "\ufeff" if line.startswith("\ufeff") else ""
        if bom:
            line = line[1:]
        if not line:
            out.append(bom)
            continue
        if line.startswith("#EXT-X-MOUFLON:URI:"):
            prefix = "#EXT-X-MOUFLON:URI:"
            uri = line[len(prefix):].strip()
            if uri:
                line = prefix + _absolute(uri)
            out.append(bom + line)
            continue
        if line.startswith("#"):
            rewritten = _rewrite_hls_tag_uri_attrs(line, _absolute)
            if rewritten is None:
                raise ValueError("atributos HLS inválidos")
            out.append(bom + rewritten)
            continue
        out.append(bom + _absolute(line))
    return "\n".join(out) + "\n"


def loopback_bypass_proxy_env(base: dict | None = None) -> dict[str, str]:
    """Entorno para ffmpeg con 127.0.0.1/localhost fuera de `no_proxy` del proxy.

    Si el usuario tiene proxy configurado, la lista validada se sirve en loopback y no
    debe enrutarse por el proxy; los segmentos remotos siguen usando `-http_proxy`.
    """
    env = dict(os.environ if base is None else base)
    existing = ""
    for key in list(env):
        if key.lower() == "no_proxy":
            existing = env.pop(key)
            break
    hosts = [h.strip() for h in existing.split(",") if h.strip()]
    for host in ("127.0.0.1", "localhost", "::1"):
        if host not in hosts:
            hosts.append(host)
    value = ",".join(hosts)
    env["no_proxy"] = value
    env["NO_PROXY"] = value
    return env


_HLS_MASTER_STREAM_TAG = "#EXT-X-STREAM-INF:"
_HLS_MASTER_MEDIA_TAG = "#EXT-X-MEDIA:"
MAX_HLS_CHILD_PLAYLISTS = 32
# Tope de una lista HLS/manifiesto leída por bloques (W-03): una respuesta manipulada
# no puede cargarse entera en memoria; el vídeo directo usa el tope compartido
# profiles.MAX_VIDEO_BYTES en core/posts.py.
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
# Tope de un medio reenviado por el proxy loopback de `local_validated_playlist_url`
# (mismo orden que `MAX_SEGMENT_BYTES` de platforms.base): evita que un upstream
# manipulado haga que ffmpeg reciba un cuerpo sin límite.
MAX_LOCAL_MEDIA_BYTES = 64 * 1024 * 1024
_LOCAL_PLAYLIST_BASE = "{LOCAL_BASE}"


def bounded_manifest_bytes(
    body: bytes | bytearray | None, limit: int = MAX_MANIFEST_BYTES,
) -> bytes | None:
    """Devuelve `body` como bytes solo si no supera `limit`; None si lo supera.

    Mismo tope que `read_limited_response` (W-03) para clientes que ya reciben el cuerpo
    en memoria (`_media_fetch` del visor): se rechaza en vez de truncar en silencio.
    """
    if body is None or len(body) > limit:
        return None
    return bytes(body)


async def read_limited_response(
    resp, limit: int, chunk_size: int = 64 * 1024,
) -> bytes | None:
    """Lee `resp.content` por bloques hasta `limit` bytes; None si lo supera.

    Nunca llama a `resp.read()`: corta la descarga en cuanto el cuerpo excede el tope,
    así que no se carga en memoria un cuerpo arbitrario.
    """
    buf = bytearray()
    async for chunk in resp.content.iter_chunked(chunk_size):
        if not chunk:
            continue
        if len(buf) + len(chunk) > limit:
            return None
        buf.extend(chunk)
    return bounded_manifest_bytes(buf, limit)


def _is_master_hls(text: str) -> bool:
    for raw in str(text or "").splitlines():
        line = raw.strip().lstrip("\ufeff")
        if line.startswith((_HLS_MASTER_STREAM_TAG, _HLS_MASTER_MEDIA_TAG)):
            return True
    return False


def _parse_master_hls(text: str, base_url: str):
    """Variantes de vídeo (en orden del manifiesto) y EXT-X-MEDIA con URI de una maestra."""
    lines = [raw.strip().lstrip("\ufeff") for raw in str(text or "").splitlines()]
    lines = [line for line in lines if line]
    variants: list[dict] = []
    media: list[dict] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if _hls_tag_attrs(line) is None:
            return None
        if line.startswith(_HLS_MASTER_MEDIA_TAG):
            uri = _hls_attr(line, "URI")
            if uri:
                media.append({
                    "line": line,
                    "url": urljoin(base_url, uri),
                    "type": (_hls_attr(line, "TYPE") or "").upper(),
                    "group_id": _hls_attr(line, "GROUP-ID") or "",
                    "default": (_hls_attr(line, "DEFAULT") or "").upper() == "YES",
                })
        elif line.startswith(_HLS_MASTER_STREAM_TAG):
            j = i + 1
            while j < len(lines) and lines[j].startswith("#"):
                j += 1
            if j >= len(lines):
                return None
            variants.append({
                "line": line,
                "url": urljoin(base_url, lines[j]),
                "audio_group": _hls_attr(line, "AUDIO") or "",
            })
            i = j
        i += 1
    return variants, media


async def resolve_validated_hls_playlist(
    text: str,
    base_url: str,
    *,
    fetch_text,
    validate=None,
) -> dict[str, str] | None:
    """Valida una lista HLS y resuelve en Python sus playlists hijas (decisión W-01 (a)).

    Devuelve `{ruta_local: texto_reescrito}` listo para `local_validated_playlist_url`, o
    None si la lista no es HLS válida o algún destino/playlist hija no pasa la validación.
    - Lista de medios: se devuelve tal cual reescrita con URI absolutas validadas.
    - Lista maestra: se validan las URI del nivel maestro y se descargan y validan solo las
      playlists hijas que se van a seguir: la primera variante (la política por defecto de
      ffmpeg: la sonda con ffmpeg 2026-10 confirmó que elige la primera aunque sondee todas)
      y el audio predeterminado de su grupo (el primero si ninguno es DEFAULT=YES). Los
      hijos no elegidos (otras variantes, otros audios) no se descargan, así que un 404 o
      una playlist rota en ellos no tumba la maestra. El resto de URI= ya se validó en el
      nivel maestro y no se incluye en la salida. A ffmpeg se le sirve en loopback una
      playlist de medios (o una maestra local mínima que solo apunta a video/audio locales
      ya validados), nunca la maestra remota.
    - Las maestras anidadas se rechazan (el HLS solo admite maestra -> medios) y cualquier
      fallo de red/validación del hijo elegido falla cerrado. Como máximo se admite una
      lista de 32 hijas declaradas.
    """
    check = validate or safe_remote_url
    if not is_hls_playlist(text):
        return None
    if not await hls_playlist_urls_allowed(text, base_url, validate=check):
        return None
    if not _is_master_hls(text):
        return {"/playlist.m3u8": rewrite_hls_playlist_urls(text, base_url)}
    parsed = _parse_master_hls(text, base_url)
    if parsed is None:
        return None
    variants, media = parsed
    if not variants:
        return None
    child_urls: list[str] = []
    for url in [v["url"] for v in variants] + [
        m["url"] for m in media if m["type"] == "AUDIO"
    ]:
        if url not in child_urls:
            child_urls.append(url)
    if not child_urls or len(child_urls) > MAX_HLS_CHILD_PLAYLISTS:
        return None
    # Solo se descargan los hijos elegidos: la primera variante y, si su grupo AUDIO
    # tiene entradas con URI, el audio predeterminado (o el primero). Un fallo en un hijo
    # no elegido no se toca; uno en el elegido rechaza la resolución (fallo cerrado).
    chosen = variants[0]
    audio_group = chosen.get("audio_group") or ""
    audio_entries = [
        m for m in media
        if m["type"] == "AUDIO" and m["group_id"] == audio_group
    ] if audio_group else []
    audio_entry = None
    if audio_entries:
        audio_entry = next((m for m in audio_entries if m["default"]), audio_entries[0])
    chosen_urls = [chosen["url"]]
    if audio_entry is not None and audio_entry["url"] not in chosen_urls:
        chosen_urls.append(audio_entry["url"])
    resolved: dict[str, str] = {}
    for child_url in chosen_urls:
        if not await check(child_url):
            return None
        try:
            child_text = await fetch_text(child_url)
        except asyncio.CancelledError:
            raise
        except Exception:
            return None
        if not isinstance(child_text, str) or not is_hls_playlist(child_text):
            return None
        if _is_master_hls(child_text):
            return None
        child_base = getattr(child_text, "final_url", None) or child_url
        if not await hls_playlist_urls_allowed(child_text, child_base, validate=check):
            return None
        resolved[child_url] = rewrite_hls_playlist_urls(child_text, child_base)
    video = resolved[chosen["url"]]
    if audio_entry is None:
        return {"/playlist.m3u8": video}
    audio_line = _rewrite_hls_tag_uri_attrs(
        audio_entry["line"], lambda _value: "%s/audio.m3u8" % _LOCAL_PLAYLIST_BASE,
    )
    if audio_line is None:
        return None
    master = "\n".join([
        "#EXTM3U",
        audio_line,
        chosen["line"],
        f"{_LOCAL_PLAYLIST_BASE}/video.m3u8",
    ]) + "\n"
    return {
        "/playlist.m3u8": master,
        "/video.m3u8": video,
        "/audio.m3u8": resolved[audio_entry["url"]],
    }


def _localize_hls_media_urls(text: str, register) -> str:
    """Sustituye las URI remotas de una lista ya validada por rutas al proxy local.

    Las playlists hijas locales con marcador `{LOCAL_BASE}` se dejan intactas; el resto de
    URIs (segmentos, claves, mapas, tags MOUFLON) pasan por `register`, que devuelve la ruta
    `/media/<id>` del servidor loopback para que ffmpeg nunca hable con el host remoto.
    """
    def _map(raw: str) -> str:
        value = raw.strip()
        if not value or value.startswith(_LOCAL_PLAYLIST_BASE):
            return raw
        return register(value)

    normalized = str(text or "").lstrip("\ufeff \t\r\n")
    out: list[str] = []
    for raw in normalized.splitlines():
        line = raw.strip()
        bom = "\ufeff" if line.startswith("\ufeff") else ""
        if line.startswith("\ufeff"):
            line = line.lstrip("\ufeff")
        if not line:
            out.append(bom)
            continue
        if line.startswith("#EXT-X-MOUFLON:URI:"):
            prefix = "#EXT-X-MOUFLON:URI:"
            uri = line[len(prefix):].strip()
            if uri:
                mapped = _map(uri)
                if mapped != uri:
                    line = prefix + mapped
            out.append(bom + line)
            continue
        if line.startswith("#"):
            rewritten = _rewrite_hls_tag_uri_attrs(line, _map)
            if rewritten is None:
                raise ValueError("atributos HLS inválidos")
            out.append(bom + rewritten)
            continue
        mapped = _map(line)
        out.append(bom + (line if mapped == line else mapped))
    return "\n".join(out) + "\n"


class _LoopbackPlaylistServer(ThreadingHTTPServer):
    """Servidor efímero solo en 127.0.0.1; no comparte ni reutiliza puerto entre descargas."""

    allow_reuse_address = False
    allow_reuse_port = False
    daemon_threads = True


@contextmanager
def local_validated_playlist_url(
    text: str | dict[str, str],
    *,
    validate=None,
    headers: dict[str, str] | None = None,
    proxy: str | None = None,
):
    """Sirve listas HLS validadas en loopback y descarga sus medios validando cada salto.

    Acepta un único texto (servido en `/playlist.m3u8`) o un mapa `{ruta: texto}` devuelto
    por `resolve_validated_hls_playlist`. ffmpeg necesita leer la lista por HTTP para
    aceptar `-user_agent`/`-referer`/`-headers`, pero no se le entregan URI remotas:
    todas las URI embebidas (segmentos, claves, mapas) se reescriben a rutas `/media/<id>`
    de este servidor loopback. Al pedir cada medio, Python descarga la URL remota con
    `safe_aiohttp_get` validando la URL y cada `Location` con `validate`/`safe_remote_url`
    (decisión W-02 (a)): `-max_redirects 0` de ffmpeg no se propaga al demuxer HLS, así
    que la única forma de cerrar las redirecciones hijas es que ffmpeg no hable con el
    remoto. Las redirecciones públicas se siguen y las privadas devuelven 403 sin tocar el
    destino. El marcador `{LOCAL_BASE}` se sustituye por la URL base del servidor para que
    las playlists hijas locales sean absolutas.

    Seguridad (W-05):
    - Cada descarga usa un token aleatorio propio en la ruta `/<token>/playlist.m3u8` y
      `/<token>/media/<id>` (también en las playlists hijas). Cualquier petición sin ese
      token o con el token de otra descarga recibe 404 y nunca ve la lista ni los medios,
      porque la lista reescrita contiene rutas internas y el proxy accede a las URLs
      firmadas remotas por cuenta de ffmpeg.
    - Cada llamada crea su propio servidor en un puerto efímero de 127.0.0.1 con
      `allow_reuse_address=False`, su propio token y sus propios cierres de `bodies` y
      `media_urls`: descargas concurrentes no comparten puerto, token ni respuestas.
    - El servidor se cierra siempre en `finally` (salida normal, excepción o cancelación
      de la tarea que espera dentro del contexto), incluido fallo durante la construcción
      de las listas o el arranque del hilo. El llamador debe mantener el contexto solo
      mientras ffmpeg vaya a leer la lista o sus medios (vida mínima del proceso ffmpeg).
    - El token también aparece en la URL de `-i` que se pasa a ffmpeg en `argv`, visible
      para otros procesos del mismo usuario. Decisión aceptada (X-04): el token protege de
      terceros locales que no controlan la máquina (p. ej. una página del navegador
      haciendo peticiones a 127.0.0.1), no de un proceso del mismo usuario, que ya puede
      leer los datos de la app o inspeccionar a ffmpeg; pasarlo por fichero/pipe obligaría
      a cambiar el protocolo de entrada de ffmpeg sin ganancia real en ese modelo.
    - El proxy `/media` valida cada URL con `safe_aiohttp_get`/`safe_remote_url`, pero
      aiohttp vuelve a resolver el DNS al conectar: se mantiene la limitación TOCTOU/DNS
      rebinding documentada en este módulo y en `_media_fetch` (fijar la IP exigiría un
      conector/resolver propio y rompería SNI/proxies). El tamaño de cada medio se acota
      por `Content-Length` y en streaming con `MAX_LOCAL_MEDIA_BYTES`; si se excede, se
      corta la respuesta.
    """
    playlists = (
        {"/playlist.m3u8": str(text)}
        if isinstance(text, str)
        else {"/" + str(path).lstrip("/"): str(content) for path, content in text.items()}
    )
    media_urls: list[str] = []
    media_index: dict[str, int] = {}
    # Token aleatorio por descarga, ligado a todas las rutas que se entregan a ffmpeg.
    token = secrets.token_urlsafe(32)
    token_bytes = token.encode("utf-8")

    def _register(remote_url: str) -> str:
        idx = media_index.get(remote_url)
        if idx is None:
            idx = len(media_urls)
            media_index[remote_url] = idx
            media_urls.append(remote_url)
        # ffmpeg rechaza segmentos HLS cuya URL no tenga una extensión permitida
        # (allowed_segment_extensions); conservamos la extensión original, también cuando
        # solo aparece al final de la query (`/get?file=seg.ts`).
        clean_url = remote_url.split("#", 1)[0]
        ext_match = re.search(r"(\.[A-Za-z0-9]{1,8})$", urlsplit(clean_url).path)
        if not ext_match:
            ext_match = re.search(r"(\.[A-Za-z0-9]{1,8})$", clean_url)
        if not ext_match:
            ext_match = re.search(r"(\.[A-Za-z0-9]{1,8})(?=&|$)", clean_url)
        suffix = ext_match.group(1) if ext_match else ""
        return f"{_LOCAL_PLAYLIST_BASE}/media/{idx}{suffix}"

    base_headers = {
        str(key): str(value) for key, value in (headers or {}).items()
        if value is not None and str(value).strip()
    }
    check_url = validate or safe_remote_url
    proxy_url = str(proxy or "").strip() or None
    bodies: dict[str, bytes] = {}

    class _Handler(BaseHTTPRequestHandler):
        def _send_empty(self, status: int) -> None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            self._headers_sent = True

        def _upstream_headers(self) -> dict[str, str]:
            skip = {
                "host", "connection", "keep-alive", "proxy-connection",
                "transfer-encoding", "te", "trailer", "upgrade",
                "content-length", "accept-encoding",
            }
            out: dict[str, str] = {}
            for key, value in self.headers.items():
                if key.lower() in skip or not str(value).strip():
                    continue
                out[key] = value
            # Las cabeceras explícitas del llamador (UA/Referer/plataforma) prevalecen.
            out.update(base_headers)
            return out

        def _safe_send_empty(self, status: int) -> None:
            if self._headers_sent:
                return
            try:
                self._send_empty(status)
            except OSError:
                pass

        def _proxy_media(self, remote_url: str) -> None:
            self._headers_sent = False
            try:
                asyncio.run(self._proxy_media_async(remote_url))
            except UnsafeRemoteUrl:
                self._safe_send_empty(403)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            except Exception:
                self._safe_send_empty(502)

        async def _proxy_media_async(self, remote_url: str) -> None:
            import aiohttp

            timeout = aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=300)
            async with aiohttp.ClientSession(proxy=proxy_url) as session:
                async with safe_aiohttp_get(
                    session, remote_url, validate=check_url,
                    headers=self._upstream_headers(), timeout=timeout,
                ) as resp:
                    status = int(getattr(resp, "status", 0) or 0)
                    if status not in (200, 206):
                        if 400 <= status < 600:
                            self._send_empty(status)
                        else:
                            self._send_empty(502)
                        return
                    ctype = str(resp.headers.get("Content-Type") or "")
                    low_ctype = ctype.lower()
                    if (
                        "mpegurl" in low_ctype or "m3u8" in low_ctype
                        or "dash+xml" in low_ctype or "xml" in low_ctype
                    ):
                        # Defensa en profundidad: /media/ solo sirve medios, nunca playlists
                        # (una playlist hija sin localizar volvería a exponer URI remotas).
                        self._send_empty(502)
                        return
                    encoding = resp.headers.get("Content-Encoding")
                    length = resp.headers.get("Content-Length")
                    if length and not encoding:
                        try:
                            if int(length) > MAX_LOCAL_MEDIA_BYTES:
                                self._send_empty(502)
                                return
                        except (TypeError, ValueError):
                            pass
                    chunks = resp.content.iter_chunked(64 * 1024)
                    try:
                        first = await chunks.__anext__()
                    except StopAsyncIteration:
                        first = b""
                    if len(first) > MAX_LOCAL_MEDIA_BYTES:
                        self._send_empty(502)
                        return
                    head = bytes(first[:4096]).decode("utf-8", "replace").lower()
                    if (
                        head.lstrip("\ufeff \t\r\n").startswith("#extm3u")
                        or "<mpd" in head or "dash:profile" in head
                    ):
                        self._send_empty(502)
                        return
                    self.send_response(status)
                    if ctype:
                        self.send_header("Content-Type", ctype)
                    if status == 206:
                        content_range = resp.headers.get("Content-Range")
                        if content_range:
                            self.send_header("Content-Range", str(content_range))
                    if length and not encoding:
                        self.send_header("Content-Length", str(length))
                    self.end_headers()
                    self._headers_sent = True
                    sent = len(first)
                    if first:
                        self.wfile.write(first)
                    async for chunk in chunks:
                        if not chunk:
                            continue
                        if sent + len(chunk) > MAX_LOCAL_MEDIA_BYTES:
                            # Tope en streaming (cuerpo sin Content-Length o que miente):
                            # se corta cuanto antes y se cierra la conexión.
                            self.close_connection = True
                            return
                        self.wfile.write(chunk)
                        sent += len(chunk)

        def _serve_get(self):
            raw_path = self.path.split("?", 1)[0]
            parts = raw_path.split("/", 2)
            if len(parts) != 3 or not parts[1]:
                self._send_empty(404)
                return
            # http.server decodifica self.path como latin-1; comparar en bytes evita el
            # TypeError de hmac.compare_digest con caracteres no ASCII.
            try:
                supplied = parts[1].encode("utf-8")
            except UnicodeEncodeError:
                self._send_empty(404)
                return
            if not hmac.compare_digest(supplied, token_bytes):
                self._send_empty(404)
                return
            path = "/" + parts[2]
            body = bodies.get(path)
            if body is not None:
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.apple.mpegurl")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self._headers_sent = True
                self.wfile.write(body)
                return
            if path.startswith("/media/"):
                match = re.fullmatch(r"(\d+)(?:\.[A-Za-z0-9]{1,8})?", path[len("/media/"):])
                if match and int(match.group(1)) < len(media_urls):
                    self._proxy_media(media_urls[int(match.group(1))])
                    return
            self._send_empty(404)

        def do_GET(self):
            self._headers_sent = False
            try:
                self._serve_get()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            except Exception:
                # Peticiones basura nunca dejan tracebacks en stderr: 404 limpio.
                self._safe_send_empty(404)

        def log_message(self, *args):
            pass

    server = _LoopbackPlaylistServer(("127.0.0.1", 0), _Handler)
    thread: threading.Thread | None = None
    try:
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}/{token}"
        for path, content in playlists.items():
            localized = _localize_hls_media_urls(content, _register)
            bodies[path] = localized.replace(_LOCAL_PLAYLIST_BASE, base).encode("utf-8")
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True,
        )
        thread.start()
        yield f"{base}/playlist.m3u8"
    finally:
        try:
            if thread is not None:
                server.shutdown()
                thread.join(timeout=5)
        finally:
            server.server_close()


async def hls_playlist_urls_allowed(text: str, base_url: str, *, validate=None) -> bool:
    """True si la lista HLS es sintácticamente válida y todas sus URLs son públicas."""
    check = validate or safe_remote_url
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        found = _hls_line_urls(line, base_url)
        if found is None:
            return False
        for url in found:
            if not await check(url):
                return False
    return True

