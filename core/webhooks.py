"""Avisos a un webhook: Discord, ntfy, Telegram o cualquier URL que acepte JSON.

El cuerpo se configura en Ajustes con marcadores que se rellenan solos:

- `{title}`: título del aviso («En directo», «Vídeo listo»...).
- `{message}`: texto del aviso.
- `{target}`: a qué se refiere (`model:Chaturbate::usuario`, `view:render`...).
- `{model}` y `{platform}`: sacados de `target` cuando es de un modelo.
- `{time}`: fecha y hora locales.

Los valores se escapan como JSON, así que la plantilla por defecto (formato de Discord)
sigue siendo válida aunque el mensaje lleve comillas o saltos de línea.
"""
from __future__ import annotations

import json
import time

import aiohttp

from core import i18n
from core.url_safety import redact_url, redact_webhook_tokens

DEFAULT_TEMPLATE = '{"content": "{title}: {message}"}'


def _values(title: str, message: str, target: str | None) -> dict[str, str]:
    model = platform = ""
    if target and target.startswith("model:"):
        plat, _, user = target[len("model:"):].partition("::")
        platform, model = plat, user
    return {
        "title": title,
        "message": message,
        "target": target or "",
        "model": model,
        "platform": platform,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def render_body(template: str, values: dict[str, str]) -> str:
    """Rellena los marcadores escapando cada valor como texto JSON."""
    body = (template or "").strip() or DEFAULT_TEMPLATE
    for name, value in values.items():
        escaped = json.dumps(str(value), ensure_ascii=False)[1:-1]
        body = body.replace("{" + name + "}", escaped)
    return body


async def send(session: aiohttp.ClientSession, url: str, template: str,
               title: str, message: str, target: str | None = None,
               timeout: float = 15.0) -> bool:
    """Envía el aviso. Nunca lanza: un webhook caído no debe parar la grabación."""
    body = render_body(template, _values(title, message, target))
    safe_url = redact_url(url)
    try:
        async with session.post(
            url,
            data=body.encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "StreamRecorder"},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            if resp.status >= 300:
                print(i18n.tr("[!] Webhook: HTTP {status} de {url}",
                              status=resp.status, url=safe_url))
                return False
            return True
    except Exception as exc:  # noqa: BLE001
        detail = redact_webhook_tokens(str(exc).replace(url, safe_url))
        print(i18n.tr("[!] Webhook: no se pudo enviar a {url}: {exc}",
                      url=safe_url, exc=detail))
        return False
