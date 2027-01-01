from platforms.base import BasePlatform, TransientPlatformError


class ChaturbatePlatform(BasePlatform):
    name = "Chaturbate"
    api_host = "chaturbate.com"
    # Chaturbate devuelve 429 si se consulta muy seguido (se comprobó: >1 petición/s ya bloquea).
    api_min_interval = 2.5
    # El CDN responde «403 w3: Forbidden» a clientes de script (aiohttp, requests, ffmpeg):
    # solo acepta la huella TLS/HTTP2 de un navegador para las listas y los segmentos.
    media_needs_browser_tls = True

    async def get_stream_url(self, username: str) -> str | None:
        clean_user = username.strip()
        api_url = f"https://chaturbate.com/api/chatvideocontext/{clean_user}/"

        # RateLimited se propaga: el bucle lo registra en vez de tomarlo como "desconectada".
        # Prioridad alta: es la consulta que decide si hay que grabar; las tareas de fondo
        # (posts, perfiles, fotos) esperan su turno sin robarle huecos.
        status, data = await self._api_get_json(api_url, priority=10)
        key = clean_user.lower()
        if status != 200 or not isinstance(data, dict):
            # 403 con motivo (sala baneada, eliminada...) se muestra en el panel
            if status == 403 and isinstance(data, dict) and data.get("detail"):
                self.viewer_counts.pop(key, None)
                self.unrecordable[key] = str(data["detail"])
                return None
            # Un 5xx, un 403 de WAF sin detalle o un 200 sin JSON válido son fallos
            # pasajeros: no convierten a la modelo en "offline" ni pisan su estado.
            if status == 200 or (isinstance(status, int) and status >= 500) or status in (403, 408, 409, 425):
                raise TransientPlatformError(
                    f"Chaturbate respondió HTTP {status if status else 'sin respuesta'}"
                )
            self.viewer_counts.pop(key, None)
            return None
        self.unrecordable.pop(key, None)
        self._remember_viewers(clean_user, data)

        room_status = str(data.get("room_status", "")).lower()
        hls_source = data.get("hls_source") or ""

        if room_status == "public" and hls_source:
            self.unrecordable.pop(key, None)
            return str(hls_source).strip()

        if room_status and room_status not in ("offline", "public"):
            # Sigue en directo pero en privado, en grupo, de pago o con contraseña:
            # no hay emisión pública que grabar y conviene explicarlo en la ficha.
            self.unrecordable[key] = (
                "En directo, pero está en privado: no hay emisión pública que grabar"
            )
        else:
            self.unrecordable.pop(key, None)

        return None

    async def photo_video_links(self, set_id: int) -> list[str]:
        """URLs públicas de un conjunto gratuito de fotos o vídeos de su galería."""
        try:
            set_id = int(set_id)
        except (TypeError, ValueError):
            return []
        status, data = await self._api_get_json(
            f"https://chaturbate.com/photo_videos/api/photoset_links/{set_id}/",
            headers={**self.headers,
                     "Accept": "application/json, text/javascript, */*; q=0.01",
                     "X-Requested-With": "XMLHttpRequest",
                     "Referer": "https://chaturbate.com/"},
        )
        urls = data.get("urls") if status == 200 and isinstance(data, dict) else None
        return [str(u) for u in urls or [] if isinstance(u, str) and u.startswith("https://")]
