import asyncio
from pathlib import Path
import re
from typing import Any
import aiohttp

from .base import BasePlatform


class StripchatPlatform(BasePlatform):
    name = "Stripchat"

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
            async with self.session.get(page_url, headers=page_headers, timeout=15) as resp:
                if resp.status != 200:
                    return None
                html_text = await resp.text(errors="ignore")
        except Exception:
            return None

        if not html_text:
            return None

        # Comprobar estado de emisión en viewCamBase o JSON embebido
        is_live_match = re.search(r'"isLive"\s*:\s*(true|false)', html_text, flags=re.IGNORECASE)
        status_match = re.search(r'"status"\s*:\s*"([^"]+)"', html_text, flags=re.IGNORECASE)

        is_live = bool(is_live_match and is_live_match.group(1).lower() == "true")
        status = status_match.group(1).lower() if status_match else ""

        # Solo capturar transmisiones públicas en directo
        if not is_live or status != "public":
            return None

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
        video_url, _ = await self._resolve_playlists(stream_url)
        return video_url if video_url and video_url != stream_url else None

    async def record_stream(
        self,
        stream_url: str,
        session_dir: Path,
        stop_event: asyncio.Event | None = None,
    ) -> Path:
        return await super().record_stream(stream_url, session_dir, stop_event=stop_event)
