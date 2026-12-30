import asyncio
from pathlib import Path
import re
from typing import Any
import aiohttp

from core.url_safety import safe_aiohttp_get, safe_remote_url
from .base import BasePlatform, RateLimited, TransientPlatformError, _HostThrottle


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
        # "fulfilled"); hay que quedarnos con el estado real de la cámara.
        cam_statuses = {"public", "private", "groupShow", "p2p", "p2pVoice", "off", "idle", "statusOff"}
        status = ""
        for sm in re.finditer(r'"status"\s*:\s*"([^"]+)"', html_text, flags=re.IGNORECASE):
            val = sm.group(1).strip()
            if val.lower() in cam_statuses:
                status = val.lower()
                break

        is_live = False
        viewcam = re.search(
            r'"(?:viewCam|viewCamBase)"\s*:\s*\{.*?"model"\s*:\s*\{(?P<model>[^{}]{0,4000}?)\}',
            html_text, flags=re.IGNORECASE | re.DOTALL,
        )
        model_block = viewcam.group("model") if viewcam else html_text
        live_match = re.search(r'"isLive"\s*:\s*(true|false)', model_block, flags=re.IGNORECASE)
        if live_match:
            is_live = live_match.group(1).lower() == "true"
        elif status == "public":
            # Respaldo: algunos layouts solo exponen el estado público.
            is_live = True

        key = clean_user.lower()
        # Solo capturar transmisiones públicas en directo
        if not is_live or status != "public":
            if status in ("private", "groupshow", "p2p", "p2pvoice", "p2p_voice"):
                self.unrecordable[key] = (
                    "En directo, pero está en privado: no hay emisión pública que grabar"
                )
            else:
                self.unrecordable.pop(key, None)
            return None
        self.unrecordable.pop(key, None)

        # Extraer identificador interno de stream (streamName numérico)
        stream_matches = re.findall(r'"streamName"\s*:\s*"([^"]+)"', html_text)
        stream_str = None
        for sm in stream_matches:
            val = sm.strip()
            if val and val != "null":
                stream_str = val
                break

        if not stream_str:
            return None

        if stream_str.startswith("http"):
            return stream_str

        # Extraer CDN activa
        cdn_match = re.search(r'"hlsStreamHost"\s*:\s*"([^"]+)"', html_text)
        cdn_host = cdn_match.group(1).strip() if cdn_match else "doppiocdn.media"
        if not cdn_host or "." not in cdn_host:
            cdn_host = "doppiocdn.media"

        # Construir URL del master playlist multivariante con sufijo _auto
        return f"https://edge-hls.{cdn_host}/hls/{stream_str}/master/{stream_str}_auto.m3u8"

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
