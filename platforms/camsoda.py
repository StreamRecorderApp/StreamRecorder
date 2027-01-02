# platforms/camsoda.py
import html
from html.parser import HTMLParser
import json
import re
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from core import i18n
from core.url_safety import safe_aiohttp_get, safe_browser_get, safe_remote_url
from platforms.base import BasePlatform, RateLimited, TransientPlatformError, _HostThrottle

_PRIVATE_MODES = {
    "private", "group", "groupshow", "p2p", "p2pvoice",
    "hidden", "password", "ticket",
}
_PRIVATE_REASON = "En directo, pero está en privado: no hay emisión pública que grabar"
_BLOCKED_REASON = (
    "CamSoda no devuelve la sala (posible bloqueo de Cloudflare o sala privada)"
)
_CHALLENGE_MARKERS = (
    "just a moment", "__cf_chl", "cf-browser-verification", "challenge-platform",
)
# Estados que ambos caminos (estado de la página y API antigua) tratan como emisión pública.
_PUBLIC_STATUSES = ("online", "public", "1", "true")
_EXPLICIT_URL_FIELDS = (
    "master_url", "hls_url", "stream_url", "streamUrl", "hlsPlaylist",
    "playlist_url", "url",
)
# Dominios CDN de CamSoda a los que se permite enviar el token de la sala.
_ALLOWED_CDN_DOMAINS = ("livemediahost.com",)
_NETLOC_RE = re.compile(r"^[A-Za-z0-9.-]+$")


def _allowed_cdn_url(url: str) -> str | None:
    """Acepta solo https y hosts de la allowlist CDN (sin puerto, usuario ni ruta en el host)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme.lower() != "https":
        return None
    netloc = parts.netloc
    if not netloc or not _NETLOC_RE.fullmatch(netloc):
        return None
    hostname = (parts.hostname or "").lower()
    if not hostname or any(not label for label in hostname.split(".")):
        return None
    if not any(
        hostname == domain or hostname.endswith("." + domain)
        for domain in _ALLOWED_CDN_DOMAINS
    ):
        return None
    return url


def _with_token(url: str, token: object) -> str | None:
    """Añade el token conservando la query que ya traiga la URL (y sin duplicarlo)."""
    if not token:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    query = parse_qsl(parts.query, keep_blank_values=True)
    if not any(k == "token" for k, _ in query):
        query.append(("token", str(token)))
    return urlunsplit(parts._replace(query=urlencode(query)))


class _PreloadedStateParser(HTMLParser):
    """Extrae el JSON del `<script id="__PRELOADED_STATE__">` sin regex sobre el HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.capturing = False
        self.found = False
        self.chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "script" or self.found or self.capturing:
            return
        attrs_map = {str(k).lower(): v for k, v in attrs}
        if attrs_map.get("id") == "__PRELOADED_STATE__":
            self.capturing = True
            self.chunks = []

    def handle_data(self, data):
        if self.capturing:
            self.chunks.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.capturing:
            self.capturing = False
            self.found = True


def _preloaded_state(html_text: str) -> dict | None:
    if not isinstance(html_text, str) or "__PRELOADED_STATE__" not in html_text:
        return None
    parser = _PreloadedStateParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:
        return None
    if not parser.found:
        return None
    raw = "".join(parser.chunks).strip()
    if not raw:
        return None
    unescaped = html.unescape(raw)
    for candidate in (raw, unescaped) if unescaped != raw else (raw,):
        try:
            state = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        return state if isinstance(state, dict) else None
    return None


def _room_from_state(state: dict, username: str) -> dict | None:
    chat = state.get("chatRoom")
    if not isinstance(chat, dict):
        return None
    rooms = chat.get("roomByUsername")
    if not isinstance(rooms, dict):
        return None
    key = username.strip().lower()
    direct = rooms.get(username) or rooms.get(key)
    if isinstance(direct, dict):
        return direct
    for name, room in rooms.items():
        if isinstance(name, str) and name.lower() == key and isinstance(room, dict):
            return room
    return None


def _explicit_stream_url(stream: dict) -> str | None:
    for field in _EXPLICIT_URL_FIELDS:
        value = stream.get(field)
        if isinstance(value, str) and value.strip().lower().startswith(("http://", "https://")):
            return value.strip()
    return None


def _state_viewers(room: dict, stream: dict) -> dict:
    """Combina room y stream para que `_remember_viewers` vea ambos (stream tiene prioridad)."""
    data: dict = {}
    if isinstance(room, dict):
        data.update(room)
    if isinstance(stream, dict):
        data.update(stream)
    return data


def _build_master_url(stream: dict) -> str | None:
    try:
        token = stream.get("token")
        explicit = _explicit_stream_url(stream)
        if explicit:
            if not _allowed_cdn_url(explicit):
                return None
            return _with_token(explicit, token)

        stream_name = str(stream.get("stream_name") or "").strip().strip("/")
        edges = stream.get("edge_servers") or []
        if not stream_name or not isinstance(edges, list):
            return None
        edge_raw = next(
            (str(item).strip() for item in edges if isinstance(item, str) and item.strip()),
            "",
        )
        if not edge_raw:
            return None
        if ".m3u8" in edge_raw.lower():
            url = edge_raw if edge_raw.lower().startswith(("http://", "https://")) else f"https://{edge_raw}"
            if not _allowed_cdn_url(url):
                return None
            return _with_token(url, token)

        candidate = edge_raw if "://" in edge_raw else f"https://{edge_raw}"
        if not _allowed_cdn_url(candidate):
            return None
        parts = urlsplit(candidate)
        path = parts.path.strip("/")
        prefix = f"https://{parts.netloc}" + (f"/{path}" if path else "")
        safe_name = quote(stream_name, safe="/-_.~")
        url = f"{prefix}/{safe_name}_v1/index.m3u8?multitrack=true&filter=tracks:v4v3v2v1"
        if token:
            url += f"&token={quote(str(token), safe='')}"
        return url
    except ValueError:
        return None


def _looks_like_challenge(html_text: str) -> bool:
    lower = str(html_text or "")[:20000].lower()
    return any(marker in lower for marker in _CHALLENGE_MARKERS)


def _parse_retry_after(headers_obj) -> float:
    retry_after = 90.0
    try:
        raw = headers_obj.get("Retry-After") or headers_obj.get("retry-after")
        if raw is not None:
            retry_after = max(5.0, min(600.0, float(raw)))
    except (AttributeError, TypeError, ValueError):
        pass
    return retry_after


class CamSodaPlatform(BasePlatform):
    name = "CamSoda"
    api_min_interval = 0.4
    # Los CDN de CamSoda (livemediahost.com) responden 403 a aiohttp/ffmpeg y 200
    # solo con la huella TLS de un navegador; el visor y la grabación lo heredan.
    media_needs_browser_tls = True

    async def _wait_host(self, host: str) -> None:
        remaining = _HostThrottle.cooldown_remaining(host)
        if remaining > 0:
            raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                      platform=self.name), retry_after=remaining)
        if self.api_min_interval > 0:
            await _HostThrottle.wait(host, self.api_min_interval, priority=10)
        remaining = _HostThrottle.cooldown_remaining(host)
        if remaining > 0:
            raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                      platform=self.name), retry_after=remaining)

    def _stream_from_room(self, room: dict, key: str) -> str | None:
        stream = room.get("stream")
        if not isinstance(stream, dict):
            stream = {}
        mode = str(room.get("mode") or "").strip().lower()
        status = str(stream.get("status") or "").strip().lower()
        if status in _PRIVATE_MODES or (mode in _PRIVATE_MODES and status != "offline"):
            self.viewer_counts.pop(key, None)
            self.unrecordable[key] = _PRIVATE_REASON
            return None
        if status not in _PUBLIC_STATUSES:
            self.viewer_counts.pop(key, None)
            self.unrecordable.pop(key, None)
            return None
        self._remember_viewers(key, _state_viewers(room, stream))
        url = _build_master_url(stream)
        self.unrecordable.pop(key, None)
        return url

    def _clear_blocked_reason(self, key: str) -> None:
        if self.unrecordable.get(key) == _BLOCKED_REASON:
            self.unrecordable.pop(key, None)

    async def get_stream_url(self, username: str) -> str | None:
        raw_user = username.strip()
        if not raw_user:
            return None
        key = raw_user.lower()
        quoted_user = quote(raw_user, safe="")
        host = "www.camsoda.com"
        page_url = f"https://{host}/es/{quoted_user}"
        page_headers = {
            **self.headers,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Referer": f"https://{host}/es/",
        }

        browser = self._browser(required=True)
        if browser is not None:
            await self._wait_host(host)
            try:
                resp = await safe_browser_get(
                    browser, page_url, validate=safe_remote_url,
                    headers=page_headers, timeout=15,
                )
            except Exception as exc:
                raise TransientPlatformError(
                    f"{type(exc).__name__}: {str(exc)[:120]}") from exc

            status = int(getattr(resp, "status_code", 0) or 0)
            if status == 429:
                retry_after = _parse_retry_after(getattr(resp, "headers", None) or {})
                _HostThrottle.set_cooldown(host, retry_after)
                raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                          platform=self.name), retry_after=retry_after)
            if status == 403:
                self.viewer_counts.pop(key, None)
                self.unrecordable[key] = _BLOCKED_REASON
                return None
            if status >= 500 or status in (408, 409, 425):
                raise TransientPlatformError(f"CamSoda respondió HTTP {status}")
            if status == 200:
                content = getattr(resp, "content", b"") or b""
                if isinstance(content, (bytes, bytearray)):
                    html_text = bytes(content).decode("utf-8", "replace")
                else:
                    html_text = str(content)
                state = _preloaded_state(html_text)
                room = _room_from_state(state, raw_user) if state else None
                if isinstance(room, dict):
                    return self._stream_from_room(room, key)
                if _looks_like_challenge(html_text):
                    self.viewer_counts.pop(key, None)
                    self.unrecordable[key] = _BLOCKED_REASON
                    return None
                # La página no trae la sala: último recurso, la API antigua.
                return await self._legacy_api_stream_url(host, quoted_user, key, raw_user)
            self.viewer_counts.pop(key, None)
            self._clear_blocked_reason(key)
            return None

        # Sin curl_cffi no hay huella de navegador: probar la API antigua.
        return await self._legacy_api_stream_url(host, quoted_user, key, raw_user)

    async def _legacy_api_stream_url(
        self, host: str, quoted_user: str, key: str, raw_user: str,
    ) -> str | None:
        await self._wait_host(host)
        api_url = f"https://{host}/api/v1/video/rtmp/{quoted_user}"
        headers = {
            **self.headers,
            "Referer": f"https://www.camsoda.com/{quoted_user}",
            "Origin": "https://www.camsoda.com",
        }
        try:
            async with safe_aiohttp_get(
                self.session, api_url, validate=safe_remote_url,
                headers=headers, timeout=15,
            ) as resp:
                status = int(resp.status)
                if status == 429:
                    retry_after = _parse_retry_after(getattr(resp, "headers", None) or {})
                    _HostThrottle.set_cooldown(host, retry_after)
                    raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                              platform=self.name), retry_after=retry_after)
                if status == 403:
                    # Un 403 de aiohttp en la API vieja ya no significa bloqueo total:
                    # no se marca la modelo como no grabable.
                    self.viewer_counts.pop(key, None)
                    self._clear_blocked_reason(key)
                    return None
                if status >= 500 or status in (408, 409, 425):
                    raise TransientPlatformError(f"CamSoda respondió HTTP {status}")
                if status != 200:
                    self.viewer_counts.pop(key, None)
                    self._clear_blocked_reason(key)
                    return None
                data = await resp.json(content_type=None)
        except (RateLimited, TransientPlatformError):
            raise
        except Exception as exc:
            raise TransientPlatformError(
                f"{type(exc).__name__}: {str(exc)[:120]}") from exc

        if not isinstance(data, dict):
            self.viewer_counts.pop(key, None)
            self._clear_blocked_reason(key)
            return None
        self.unrecordable.pop(key, None)
        self._remember_viewers(raw_user, data)

        status = str(data.get("status", "")).lower()
        if status and status not in _PUBLIC_STATUSES:
            self.viewer_counts.pop(key, None)
            self.unrecordable.pop(key, None)
            if status in _PRIVATE_MODES:
                self.unrecordable[key] = _PRIVATE_REASON
            return None

        stream_name = data.get("stream_name")
        edge_servers = data.get("edge_servers") or []
        if stream_name and edge_servers:
            edge = str(edge_servers[0]).strip().rstrip("/")
            token = data.get("token")
            if edge.endswith(".m3u8") or ".m3u8" in edge:
                return _with_token(edge, token)
            base_m3u8 = f"{edge}/{quoted_user}/tracks-v1a1/mono.m3u8"
            return _with_token(base_m3u8, token)

        self.viewer_counts.pop(key, None)
        return None
