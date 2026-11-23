# platforms/amateurtv.py
"""AmateurTV (amateur.tv).

El dominio antiguo amateurtv.com ya no responde (fallo SSL), así que se usa la API de la web
actual: /v3/readmodel/show/{usuario}/es devuelve el estado y, si está en directo y en público,
una playlist HLS con token dentro de `videoTechnologies`.
"""
import re

from platforms.base import BasePlatform

API_URL = "https://www.amateur.tv/v3/readmodel/show/{user}/es"


class AmateurTVPlatform(BasePlatform):
    name = "AmateurTV"

    async def get_stream_url(self, username: str) -> str | None:
        clean_user = username.strip().strip("/")
        headers = {
            **self.headers,
            "Accept": "application/json, */*",
            "Referer": f"https://www.amateur.tv/{clean_user}",
        }
        try:
            async with self.session.get(API_URL.format(user=clean_user), headers=headers, timeout=15) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
        except Exception:
            return None

        if not isinstance(data, dict) or str(data.get("status", "")).lower() != "online":
            self.unrecordable.pop(clean_user.lower(), None)
            return None
        if data.get("isPublic") is False:
            return None  # en privado: no hay emisión pública que grabar

        techs = data.get("videoTechnologies") or {}
        candidates = []
        if isinstance(techs, dict):
            # Preferir las variantes HLS conocidas y luego cualquier .m3u8
            for key in ("fmp4-hls", "hls", "hlsV2"):
                val = techs.get(key)
                if isinstance(val, str):
                    candidates.append(val)
            candidates += [v for v in techs.values() if isinstance(v, str)]
        candidates += re.findall(r'https?://[^"\s]+?\.m3u8[^"\s]*', str(data))

        key = clean_user.lower()
        for url in candidates:
            if ".m3u8" in url and "dummy" not in url:
                if await self._is_encrypted(url):
                    # Emisión con cifrado de contenido (SAMPLE-AES): no se graba.
                    self.unrecordable[key] = "En directo, pero AmateurTV cifra la emisión: no se puede grabar"
                    return None
                self.unrecordable.pop(key, None)
                return url
        return None

    async def _is_encrypted(self, playlist_url: str) -> bool:
        try:
            async with self.session.get(playlist_url, headers=self.headers, timeout=15) as resp:
                text = await resp.text()
        except Exception:
            return False
        for line in text.splitlines():
            if line.startswith("#EXT-X-KEY") and "METHOD=NONE" not in line:
                return True
        return False
