# platforms/camsoda.py
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from core import i18n
from core.url_safety import safe_aiohttp_get, safe_remote_url
from platforms.base import BasePlatform, RateLimited, TransientPlatformError, _HostThrottle


def _with_token(url: str, token: object) -> str:
    """Añade el token conservando la query que ya traiga la URL (y sin duplicarlo)."""
    if not token:
        return url
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    if not any(k == "token" for k, _ in query):
        query.append(("token", str(token)))
    return urlunsplit(parts._replace(query=urlencode(query)))


class CamSodaPlatform(BasePlatform):
    name = "CamSoda"
    api_min_interval = 0.4

    async def get_stream_url(self, username: str) -> str | None:
        raw_user = username.strip()
        if not raw_user:
            return None
        key = raw_user.lower()
        quoted_user = quote(raw_user, safe="")
        host = "www.camsoda.com"
        blocked_reason = (
            "CamSoda bloquea el acceso automático (Cloudflare): no se puede comprobar ni grabar"
        )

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
                    headers_obj = getattr(resp, "headers", None) or {}
                    retry_after = 90.0
                    try:
                        raw = headers_obj.get("Retry-After") or headers_obj.get("retry-after")
                        if raw is not None:
                            retry_after = max(5.0, min(600.0, float(raw)))
                    except (TypeError, ValueError):
                        pass
                    _HostThrottle.set_cooldown(host, retry_after)
                    raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                              platform=self.name), retry_after=retry_after)
                if status == 403:
                    self.viewer_counts.pop(key, None)
                    self.unrecordable[key] = blocked_reason
                    return None
                if status >= 500 or status in (408, 409, 425):
                    raise TransientPlatformError(f"CamSoda respondió HTTP {status}")
                if status != 200:
                    self.viewer_counts.pop(key, None)
                    return None
                data = await resp.json(content_type=None)
        except (RateLimited, TransientPlatformError):
            raise
        except Exception as exc:
            raise TransientPlatformError(
                f"{type(exc).__name__}: {str(exc)[:120]}") from exc

        if not isinstance(data, dict):
            self.viewer_counts.pop(key, None)
            return None
        self.unrecordable.pop(key, None)
        self._remember_viewers(raw_user, data)

        status = str(data.get("status", "")).lower()
        if status and status not in ("online", "public", "1", "true"):
            self.viewer_counts.pop(key, None)
            self.unrecordable.pop(key, None)
            if status in ("private", "group", "groupshow", "p2p", "p2pvoice",
                          "hidden", "password", "ticket"):
                self.unrecordable[key] = (
                    "En directo, pero está en privado: no hay emisión pública que grabar"
                )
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
