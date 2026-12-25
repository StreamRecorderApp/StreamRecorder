from core import i18n
import asyncio
from pathlib import Path
from urllib.parse import urlparse
import aiohttp

from core.config_manager import ConfigManager
from platforms import (
    AmateurTVPlatform,
    CamSodaPlatform,
    ChaturbatePlatform,
    StripchatPlatform,
)

URL_PRUEBA = "https://es.chaturbate.com/saylunaa/"


def parse_url(raw_url: str) -> tuple[str, str]:
    parsed = urlparse(raw_url.strip())
    host = parsed.netloc.lower().removeprefix("www.")
    parts = [p for p in parsed.path.strip("/").split("/") if p]

    if "chaturbate.com" in host:
        return ("Chaturbate", parts[0])
    if "stripchat.com" in host:
        user = parts[1] if parts[0] in {"es", "en", "fr", "de"} and len(parts) > 1 else parts[0]
        return ("Stripchat", user)
    if "amateurtv.com" in host:
        return ("AmateurTV", parts[0])
    if "camsoda.com" in host:
        return ("CamSoda", parts[0])
    return ("Desconocida", parts[0])


async def main():
    cfg = ConfigManager("config.yaml")
    platform, user = parse_url(URL_PRUEBA)
    print(i18n.tr("Detectado -> Plataforma: {platform} | Usuario: {user}",
                  platform=platform, user=user))

    settings = {**cfg.data["settings"],
                "ffmpeg_path": cfg.data["paths"].get("ffmpeg_path", "ffmpeg")}

    async with aiohttp.ClientSession(proxy=proxy_url(config_mgr.data["settings"]) or None) as session:
        connectors = {
            "chaturbate": ChaturbatePlatform(session, settings),
            "stripchat": StripchatPlatform(session, settings),
            "amateurtv": AmateurTVPlatform(session, settings),
            "camsoda": CamSodaPlatform(session, settings),
        }
        connector = connectors.get(platform.lower())
        if not connector:
            print(i18n.tr("No hay conector para esa plataforma."))
            return

        stream_url = await connector.get_stream_url(user)
        print(i18n.tr("Stream URL:") + f" {stream_url}")

        if not stream_url:
            print(i18n.tr("No se obtuvo stream (puede estar offline, en privado o haber cambiado el endpoint)."))
            return

        temp_dir = Path(cfg.data["paths"]["temp_dir"]) / f"test_{user}"
        print(i18n.tr("Descargando segmentos de prueba en: {dir} (pulsa Ctrl+C para parar)",
                      dir=temp_dir))
        await connector.record_stream(stream_url, temp_dir)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(i18n.tr("\nPrueba detenida."))
