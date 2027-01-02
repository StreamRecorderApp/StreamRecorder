import asyncio
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse
import aiohttp

from core.url_safety import safe_aiohttp_get, safe_remote_url
from .base import BasePlatform, RateLimited, TransientPlatformError, _HostThrottle

_ALLOWED_HLS_HOST_SUFFIXES = ("doppiocdn.media",)
_DEFAULT_HLS_HOST = "doppiocdn.media"
_VIEWCAM_BLOCK_RE = re.compile(r'"(?:viewCam|viewCamBase)"\s*:\s*\{', re.IGNORECASE)


def _json_object_at(text: str, start: int, limit: int = 20000) -> str:
    """Devuelve el objeto JSON balanceado que empieza en `start` (índice de `{`)."""
    if start < 0 or start >= len(text) or text[start] != "{":
        return ""
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, min(len(text), start + limit)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return ""


def _has_model_block(html_text: str) -> bool:
    """Indica si la pagina trae un bloque viewCam/viewCamBase de la modelo."""
    return bool(_VIEWCAM_BLOCK_RE.search(html_text))


def _model_json(html_text: str) -> str:
    """Bloque `model` de la modelo, para no leer datos de otra modelo.

    La pagina puede traer varios bloques viewCam/viewCamBase (p. ej. primero el
    visor, sin streamName, y despues viewCamBase.model). Se recorren todos y se
    prefiere el que tenga streamName y sea viewCamBase.
    """
    best = ""
    best_rank: tuple[bool, bool, bool, bool] | None = None
    for vc in _VIEWCAM_BLOCK_RE.finditer(html_text):
        viewcam = _json_object_at(html_text, vc.end() - 1)
        if not viewcam:
            continue
        mm = re.search(r'"model"\s*:\s*\{', viewcam, re.IGNORECASE)
        if not mm:
            continue
        model = _json_object_at(viewcam, mm.end() - 1)
        if not model:
            continue
        has_stream = _stream_name(model) is not None
        has_identity = bool(re.search(r'"(?:id|username)"\s*:', model, re.IGNORECASE))
        is_base = "viewcambase" in vc.group(0).lower()
        if not has_stream and not has_identity and not is_base:
            continue
        has_state = bool(re.search(r'"(?:status|isLive)"\s*:', model, re.IGNORECASE))
        rank = (has_stream, is_base, has_state, has_identity)
        if best_rank is None or rank > best_rank:
            best = model
            best_rank = rank
    return best


_VIEWER_FIELDS = (
    "numUsers", "num_viewers", "viewersCount", "viewerCount", "viewer_count", "viewers",
)
_VIEWER_NESTED_FIELDS = ("totalNumber", "total", "count")


def _viewer_count(block: str) -> int | None:
    """Número de espectadores del bloque de la modelo (p. ej. `numUsers` de viewCamBase)."""
    if not block:
        return None
    for field in _VIEWER_FIELDS:
        match = re.search(
            rf'"{re.escape(field)}"\s*:\s*"?(?P<num>\d+)(?:\.\d+)?"?',
            block, re.IGNORECASE,
        )
        if match:
            return max(0, int(match.group("num")))
        obj = re.search(
            rf'"{re.escape(field)}"\s*:\s*\{{(?P<body>[^{{}}]{{0,500}})\}}',
            block, re.IGNORECASE,
        )
        if obj:
            for nested in _VIEWER_NESTED_FIELDS:
                nested_match = re.search(
                    rf'"{re.escape(nested)}"\s*:\s*"?(?P<num>\d+)(?:\.\d+)?"?',
                    obj.group("body"), re.IGNORECASE,
                )
                if nested_match:
                    return max(0, int(nested_match.group("num")))
    return None


def _explicit_playlist_url(block: str) -> str | None:
    if not block:
        return None
    for field in ("hlsPlaylist", "masterUrl", "streamUrl", "stream_url"):
        m = re.search(rf'"{re.escape(field)}"\s*:\s*"([^"]+)"', block)
        if not m:
            continue
        value = m.group(1).replace("\\/", "/").strip()
        if not value.lower().startswith(("http://", "https://")):
            continue
        try:
            path = urlparse(value).path.lower()
        except ValueError:
            continue
        if path.endswith((".m3u8", ".m3u")) or "playlist" in path or "master" in path:
            return value
    return None


def _stream_name(block: str) -> str | None:
    if not block:
        return None
    for m in re.finditer(r'"streamName"\s*:\s*"([^"]+)"', block):
        val = m.group(1).replace("\\/", "/").strip()
        if not val or val.lower() == "null":
            continue
        if val.lower().startswith(("http://", "https://")):
            return val
        if re.fullmatch(r"[A-Za-z0-9_.-]+", val):
            return val
    return None


def _allowed_hls_host(host: str) -> bool:
    candidate = host.lower().strip(".")
    if not candidate or len(candidate) > 253:
        return False
    if not re.fullmatch(r"[a-z0-9.-]+", candidate):
        return False
    if any(not label or label.startswith("-") or label.endswith("-")
           for label in candidate.split(".")):
        return False
    return any(candidate == suffix or candidate.endswith("." + suffix)
               for suffix in _ALLOWED_HLS_HOST_SUFFIXES)


def _master_base(raw_host: str) -> str:
    """Normaliza `hlsStreamHost` (con o sin esquema, con o sin `edge-hls.`)."""
    raw = str(raw_host or "").replace("\\/", "/").strip()
    host = ""
    if "://" in raw:
        try:
            parsed = urlparse(raw)
        except ValueError:
            parsed = None
        if (parsed is not None and parsed.scheme.lower() in ("http", "https")
                and not parsed.username and not parsed.password
                and parsed.path in ("", "/") and not parsed.query and not parsed.fragment):
            host = parsed.hostname or ""
    elif re.fullmatch(r"[A-Za-z0-9.-]+", raw):
        host = raw
    host = host.strip(".").lower()
    if not _allowed_hls_host(host):
        host = _DEFAULT_HLS_HOST
    if not host.startswith("edge-hls."):
        host = f"edge-hls.{host}"
    return f"https://{host}"


class StripchatPlatform(BasePlatform):
    name = "Stripchat"
    api_host = "es.stripchat.com"
    refresh_master_variants = True

    def __init__(self, session: aiohttp.ClientSession, settings: dict[str, Any] | None = None):
        super().__init__(session, settings or {})
        default_ua = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        )
        self.headers = {
            "User-Agent": default_ua,
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
            "Referer": "https://es.stripchat.com/",
        }

    async def get_stream_url(self, username: str) -> str | None:
        clean_user = username.strip()
        if not clean_user:
            return None

        # Usar el dominio localizado en español (es.stripchat.com) para evitar redirecciones o bloqueos
        page_url = f"https://es.stripchat.com/{clean_user}"
        page_headers = {
            "User-Agent": self.headers.get("User-Agent", "Mozilla/5.0"),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
            "Referer": "https://es.stripchat.com/",
        }

        try:
            # El sondeo de varias modelos a la vez se limita para no disparar el anti-bot
            # de Stripchat; las consultas de vigilancia tienen prioridad sobre perfiles/fotos.
            remaining = _HostThrottle.cooldown_remaining("es.stripchat.com")
            if remaining > 0:
                raise RateLimited("Stripchat está en enfriamiento por límite de peticiones",
                                  retry_after=remaining)
            await _HostThrottle.wait("es.stripchat.com", 0.4, priority=10)
            async with safe_aiohttp_get(
                self.session, page_url, validate=safe_remote_url,
                headers=page_headers, timeout=15,
            ) as resp:
                status = int(resp.status)
                if status == 429:
                    _HostThrottle.set_cooldown("es.stripchat.com", 90.0)
                    raise RateLimited("Stripchat bloquea por exceso de peticiones (429)",
                                      retry_after=90.0)
                if status >= 500 or status in (403, 408, 409, 425):
                    raise TransientPlatformError(f"Stripchat respondió HTTP {status}")
                if status != 200:
                    return None
                html_text = await resp.text(errors="ignore")
        except (RateLimited, TransientPlatformError):
            raise
        except Exception as exc:
            raise TransientPlatformError(
                f"{type(exc).__name__}: {str(exc)[:120]}") from exc

        if not html_text:
            return None

        # Comprobar estado de emisión en viewCamBase o JSON embebido.
        # La página trae varios "status"/"isLive" (p. ej. estado de peticiones RTK con
        # "fulfilled" o tarjetas de otras modelos); primero se mira el bloque del modelo.
        model_json = _model_json(html_text)
        has_model_block = _has_model_block(html_text)
        if has_model_block and not model_json:
            # Bloque de la modelo presente pero ilegible/truncado: no rescatar datos ajenos.
            return None
        # Con bloque de la modelo, todos los campos salen solo de él; el respaldo en el
        # HTML completo queda reservado a páginas sin viewCam/viewCamBase.
        source_text = model_json if has_model_block else html_text
        cam_statuses = {"public", "private", "groupShow", "p2p", "p2pVoice", "off", "idle", "statusOff"}
        status = ""
        for sm in re.finditer(r'"status"\s*:\s*"([^"]+)"', source_text, flags=re.IGNORECASE):
            val = sm.group(1).strip()
            if val.lower() in cam_statuses:
                status = val.lower()
                break

        is_live = False
        live_match = re.search(r'"isLive"\s*:\s*(true|false)', source_text, flags=re.IGNORECASE)
        if live_match:
            is_live = live_match.group(1).lower() == "true"
        elif status == "public":
            # Respaldo: algunos layouts solo exponen el estado público.
            is_live = True

        key = clean_user.lower()
        # Solo capturar transmisiones públicas en directo
        if not is_live or status != "public":
            self._forget_viewers(clean_user)
            if status in ("private", "groupshow", "p2p", "p2pvoice", "p2p_voice"):
                self.unrecordable[key] = (
                    "En directo, pero está en privado: no hay emisión pública que grabar"
                )
            else:
                self.unrecordable.pop(key, None)
            return None
        self.unrecordable.pop(key, None)
        viewers = _viewer_count(source_text)
        self._remember_viewers(
            clean_user, {"num_viewers": viewers} if viewers is not None else {}
        )

        # Si la página ya trae la URL de la lista (del bloque del modelo), usarla tal cual.
        explicit = _explicit_playlist_url(source_text)
        if explicit:
            return explicit

        # Extraer identificador interno de stream del modelo (no de tarjetas de otras modelos)
        stream_str = _stream_name(source_text)
        if not stream_str:
            return None

        if stream_str.startswith("http"):
            return stream_str

        # Extraer CDN activa del modelo (o del HTML solo si la página no trae bloque)
        cdn_match = re.search(r'"hlsStreamHost"\s*:\s*"([^"]+)"', source_text)
        cdn_host = cdn_match.group(1).strip() if cdn_match else _DEFAULT_HLS_HOST

        # Construir URL del master playlist multivariante con sufijo _auto
        base = _master_base(cdn_host)
        return f"{base}/hls/{stream_str}/master/{stream_str}_auto.m3u8"

    async def live_playlist_url(self, stream_url: str) -> str | None:
        # Sin los parámetros Mouflon solo se recibe el anuncio, y con ellos los segmentos van
        # ofuscados: el motor hace de intermediario (ver /api/live/hls)
        resolution = await self._resolve_playlists(stream_url)
        video_url = resolution.video_url
        return video_url if video_url and video_url != stream_url else None

    async def record_stream(
        self,
        stream_url: str,
        session_dir: Path,
        stop_event: asyncio.Event | None = None,
    ) -> Path:
        return await super().record_stream(stream_url, session_dir, stop_event=stop_event)
