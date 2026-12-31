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
import ipaddress
import os
import re
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit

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


def rewrite_hls_playlist_urls(text: str, base_url: str) -> str:
    """Devuelve la lista HLS con todas sus URI resueltas a absolutas contra base_url.

    Se usa para entregar a ffmpeg una copia local exacta de una lista ya validada: así
    ffmpeg no resuelve rutas relativas por su cuenta ni puede releer el manifiesto remoto
    (ventana TOCTOU). Todas las URI resultantes deben pasar antes por
    `hls_playlist_urls_allowed`.
    """
    def _absolute(value: str) -> str:
        return urljoin(base_url, value.strip())

    def _rewrite_attr(match: re.Match) -> str:
        value = (match.group(1) or match.group(2) or match.group(3) or "").strip()
        if not value:
            return match.group(0)
        return 'URI="%s"' % _absolute(value)

    out: list[str] = []
    for raw in str(text or "").splitlines():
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
            out.append(bom + _HLS_URI_ATTR.sub(_rewrite_attr, line))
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
_LOCAL_PLAYLIST_BASE = "{LOCAL_BASE}"


def _hls_attr(line: str, name: str) -> str | None:
    match = re.search(rf'(?:^|[:,\s]){re.escape(name)}=(?:"([^"]*)"|([^,\s]+))', line)
    if not match:
        return None
    return match.group(1) if match.group(1) is not None else match.group(2)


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
    - Lista maestra: se validan las URI del nivel maestro y se descargan y validan todas las
      playlists hijas que se van a seguir (variantes y URI= de EXT-X-MEDIA de audio; el resto
      de URI= ya se validó en el nivel maestro y no se incluye en la salida). Se elige la
      primera variante (la política por defecto de ffmpeg: la sonda con ffmpeg 2026-10
      confirmó que elige la primera aunque sondee todas) y el audio por defecto de su grupo.
      A ffmpeg se le sirve en loopback una playlist de medios (o una maestra local mínima
      que solo apunta a video/audio locales ya validados), nunca la maestra remota.
    - Las maestras anidadas se rechazan (el HLS solo admite maestra -> medios) y cualquier
      fallo de red/validación falla cerrado. Como máximo se sigue una lista de 32 hijas.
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
    resolved: dict[str, str] = {}
    for child_url in child_urls:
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
        if not await hls_playlist_urls_allowed(child_text, child_url, validate=check):
            return None
        resolved[child_url] = rewrite_hls_playlist_urls(child_text, child_url)
    chosen = variants[0]
    video = resolved[chosen["url"]]
    audio_group = chosen.get("audio_group") or ""
    audio_entries = [
        m for m in media
        if m["type"] == "AUDIO" and m["group_id"] == audio_group
    ] if audio_group else []
    audio_entry = None
    if audio_entries:
        audio_entry = next((m for m in audio_entries if m["default"]), audio_entries[0])
    if audio_entry is None:
        return {"/playlist.m3u8": video}
    audio_line = _HLS_URI_ATTR.sub(
        'URI="%s/audio.m3u8"' % _LOCAL_PLAYLIST_BASE, audio_entry["line"], count=1,
    )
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


@contextmanager
def local_validated_playlist_url(text: str | dict[str, str]):
    """Sirve listas HLS validadas en loopback y devuelve la URL local de la principal.

    Acepta un único texto (servido en `/playlist.m3u8`) o un mapa `{ruta: texto}` devuelto
    por `resolve_validated_hls_playlist`. ffmpeg necesita leer la lista por HTTP para
    aceptar `-user_agent`/`-referer`/`-headers` y propagarlos a los segmentos; servir los
    bytes ya validados desde 127.0.0.1 hace que lea exactamente lo validado sin volver a
    pedir el manifiesto remoto (sin TOCTOU). El marcador `{LOCAL_BASE}` se sustituye por
    la URL base del servidor para que las playlists hijas locales sean absolutas.
    """
    playlists = (
        {"/playlist.m3u8": str(text)}
        if isinstance(text, str)
        else {"/" + str(path).lstrip("/"): str(content) for path, content in text.items()}
    )
    bodies: dict[str, bytes] = {}

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = bodies.get(self.path.split("?", 1)[0])
            if body is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.apple.mpegurl")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    for path, content in playlists.items():
        bodies[path] = content.replace(_LOCAL_PLAYLIST_BASE, base).encode("utf-8")
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True,
    )
    thread.start()
    try:
        yield f"{base}/playlist.m3u8"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


async def hls_playlist_urls_allowed(text: str, base_url: str, *, validate=None) -> bool:
    """True si todas las URLs embebidas en la lista HLS apuntan a destinos públicos."""
    check = validate or safe_remote_url
    for url in hls_embedded_urls(text, base_url):
        if not await check(url):
            return False
    return True

