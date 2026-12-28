# platforms/camsoda.py
from platforms.base import BasePlatform


class CamSodaPlatform(BasePlatform):
    name = "CamSoda"

    async def get_stream_url(self, username: str) -> str | None:
        clean_user = username.strip()
        api_url = f"https://www.camsoda.com/api/v1/video/rtmp/{clean_user}"
        headers = {
            **self.headers,
            "Referer": f"https://www.camsoda.com/{clean_user}",
            "Origin": "https://www.camsoda.com",
        }

        try:
            async with self.session.get(api_url, headers=headers, timeout=15) as resp:
                if resp.status == 403:
                    self.unrecordable[clean_user.lower()] = (
                        "CamSoda bloquea el acceso automático (Cloudflare): no se puede comprobar ni grabar"
                    )
                    return None
                if resp.status != 200:
                    self.viewer_counts.pop(clean_user.lower(), None)
                    return None
                self.unrecordable.pop(clean_user.lower(), None)
                data = await resp.json(content_type=None)
        except Exception:
            return None

        if not isinstance(data, dict):
            self.viewer_counts.pop(clean_user.lower(), None)
            return None
        self._remember_viewers(clean_user, data)

        status = str(data.get("status", "")).lower()
        if status and status not in ("online", "public", "1", "true"):
            return None

        stream_name = data.get("stream_name")
        edge_servers = data.get("edge_servers") or []

        if stream_name and edge_servers:
            edge = str(edge_servers[0]).strip().rstrip("/")
            token = data.get("token")
            if edge.endswith(".m3u8") or ".m3u8" in edge:
                return f"{edge}?token={token}" if token and "token=" not in edge else edge
            base_m3u8 = f"{edge}/{clean_user}/tracks-v1a1/mono.m3u8"
            if token:
                return f"{base_m3u8}?token={token}"
            return base_m3u8

        return None
