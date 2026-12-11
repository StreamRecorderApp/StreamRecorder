from platforms.base import BasePlatform


class ChaturbatePlatform(BasePlatform):
    name = "Chaturbate"
    # Chaturbate devuelve 429 si se consulta muy seguido (se comprobó: >1 petición/s ya bloquea).
    api_min_interval = 2.5
    # El CDN responde «403 w3: Forbidden» a clientes de script (aiohttp, requests, ffmpeg):
    # solo acepta la huella TLS/HTTP2 de un navegador para las listas y los segmentos.
    media_needs_browser_tls = True

    async def get_stream_url(self, username: str) -> str | None:
        clean_user = username.strip()
        api_url = f"https://chaturbate.com/api/chatvideocontext/{clean_user}/"

        # RateLimited se propaga: el bucle lo registra en vez de tomarlo como "desconectada"
        status, data = await self._api_get_json(api_url)
        key = clean_user.lower()
        if status != 200 or not isinstance(data, dict):
            # 403 con motivo (sala baneada, eliminada...) se muestra en el panel
            if status == 403 and isinstance(data, dict) and data.get("detail"):
                self.unrecordable[key] = str(data["detail"])
            return None
        self.unrecordable.pop(key, None)

        room_status = str(data.get("room_status", "")).lower()
        hls_source = data.get("hls_source") or ""

        if room_status == "public" and hls_source:
            return str(hls_source).strip()

        return None
