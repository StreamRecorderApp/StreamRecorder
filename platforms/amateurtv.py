# platforms/amateurtv.py
"""AmateurTV (amateur.tv).

El dominio antiguo amateurtv.com ya no responde (fallo SSL), así que se usa la API de la web
actual: /v3/readmodel/show/{usuario}/es devuelve el estado y, si está en directo y en público,
una playlist HLS con token dentro de `videoTechnologies`.
"""
import re
from urllib.parse import urljoin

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
        seen: set[str] = set()
        encrypted = False
        # Se prueban todas las variantes: alguna puede ir sin cifrar aunque otra lo esté
        for url in candidates:
            if ".m3u8" not in url or "dummy" in url or url in seen:
                continue
            seen.add(url)
            if await self._is_encrypted(url):
                encrypted = True
                continue
            self.unrecordable.pop(key, None)
            return url
        if encrypted:
            # Todas las variantes llevan cifrado de contenido: no se graba
            self.unrecordable[key] = "En directo, pero AmateurTV cifra la emisión: no se puede grabar"
        return None

    async def _fetch_text(self, url: str) -> str | None:
        try:
            async with self.session.get(url, headers=self.headers, timeout=15) as resp:
                if resp.status != 200:
                    return None
                return await resp.text()
        except Exception:
            return None

    async def _is_encrypted(self, playlist_url: str) -> bool:
        """True si la emisión lleva cifrado. Si es una playlist maestra, la clave suele ir en la
        variante, así que se mira también la primera. Si no se puede leer, se toma por cifrada
        (mejor no grabar que guardar un vídeo inservible)."""
        text = await self._fetch_text(playlist_url)
        if text is None:
            return True

        def has_key(t: str) -> bool:
            return any(
                (ln.startswith("#EXT-X-KEY") or ln.startswith("#EXT-X-SESSION-KEY")) and "METHOD=NONE" not in ln
                for ln in t.splitlines()
            )

        if has_key(text):
            return True
        if "#EXT-X-STREAM-INF" in text:
            lines = text.splitlines()
            variant = next(
                (lines[i + 1].strip() for i, ln in enumerate(lines[:-1])
                 if ln.startswith("#EXT-X-STREAM-INF") and lines[i + 1].strip() and not lines[i + 1].startswith("#")),
                None,
            )
            if variant:
                sub = await self._fetch_text(urljoin(playlist_url, variant))
                return sub is None or has_key(sub)
        return False
