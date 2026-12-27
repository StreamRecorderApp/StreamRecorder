from core import i18n
import argparse
import asyncio
from datetime import datetime
from pathlib import Path
import re
import shutil
from urllib.parse import urlparse
import aiohttp

from core.config_manager import ConfigManager, proxy_url
from core.names import valid_username
from core.nvenc_worker import NvencWorker
from platforms import (
    AmateurTVPlatform,
    CamSodaPlatform,
    ChaturbatePlatform,
    StripchatPlatform,
)


def parse_stream_url(raw_url: str) -> tuple[str, str] | None:
    """Extrae (platform_name, username) a partir de una URL de sala."""
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"

    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    parts = [p for p in parsed.path.strip("/").split("/") if p]

    if not parts:
        return None

    if "chaturbate.com" in host:
        return ("Chaturbate", parts[0]) if valid_username(parts[0]) else None
    if "stripchat.com" in host:
        # En Stripchat a veces hay rutas tipo /es/usuario o /usuario
        username = parts[1] if parts[0] in {"es", "en", "fr", "de"} and len(parts) > 1 else parts[0]
        return ("Stripchat", username) if valid_username(username) else None
    if "amateur.tv" in host:
        # Igual que el motor: /es/usuario, /en/usuario o /usuario
        username = parts[1] if parts[0] in {"es", "en", "fr", "de"} and len(parts) > 1 else parts[0]
        return ("AmateurTV", username) if valid_username(username) else None
    if "camsoda.com" in host:
        return ("CamSoda", parts[0]) if valid_username(parts[0]) else None

    # Fallback genérico si pasa algo parecido a dominio/usuario
    clean_domain = re.sub(r"\.[^.]+$", "", host)
    return (clean_domain.capitalize(), parts[0]) if valid_username(parts[0]) else None


async def run_for_url(raw_url: str, config_mgr: ConfigManager, nvenc_worker: NvencWorker, wait_if_offline: bool = False):
    parsed = parse_stream_url(raw_url)
    if not parsed:
        print(i18n.tr("[X] No se pudo interpretar la URL: {url}", url=raw_url))
        return

    platform_name, username = parsed
    settings = {**config_mgr.data["settings"],
                "ffmpeg_path": config_mgr.data["paths"].get("ffmpeg_path", "ffmpeg")}
    temp_root = Path(config_mgr.data["paths"]["temp_dir"])
    temp_root.mkdir(parents=True, exist_ok=True)

    async with aiohttp.ClientSession(proxy=proxy_url(config_mgr.data["settings"]) or None) as http_session:
        connectors = {
            "chaturbate": ChaturbatePlatform(http_session, settings),
            "stripchat": StripchatPlatform(http_session, settings),
            "amateurtv": AmateurTVPlatform(http_session, settings),
            "camsoda": CamSodaPlatform(http_session, settings),
        }
        connector = connectors.get(platform_name.lower())
        if connector is None:
            print(i18n.tr("[X] Plataforma no soportada todavía: {platform}", platform=platform_name))
            return

        stream_url = None
        poll_interval = float(settings.get("check_interval_seconds", 30))

        while True:
            stream_url = await connector.get_stream_url(username)
            if stream_url:
                break
            if not wait_if_offline:
                print(i18n.tr("[i] {username} ({platform}) no está emitiendo en público ahora mismo.",
                              username=username, platform=platform_name))
                return
            print(i18n.tr("[i] {username} ({platform}) offline. Reintentando en {interval}s...",
                          username=username, platform=platform_name, interval=poll_interval))
            await asyncio.sleep(poll_interval)

        formatted_name = config_mgr.format_session_name(
            username=username,
            platform=platform_name,
            start_dt=datetime.now().astimezone(),
        )
        session_dir = temp_root / formatted_name

        print(i18n.tr("[+] Grabando {name}...", name=formatted_name))
        try:
            await connector.record_stream(stream_url, session_dir)
        except asyncio.CancelledError:
            print(i18n.tr("\n[i] Captura detenida manualmente en {name}.", name=formatted_name))
        except Exception as exc:
            print(i18n.tr("[!] Error durante la grabación de {name}: {exc}",
                          name=formatted_name, exc=exc))

        valid_segs = [
            f for f in session_dir.rglob("*")
            if f.is_file()
            and f.suffix.lower() in (".ts", ".mp4", ".m4s")
            and "_init." not in f.name
        ] if session_dir.exists() else []

        if valid_segs:
            print(i18n.tr("[>] Renderizando ({n} segs): {name}",
                          n=len(valid_segs), name=formatted_name))
            await nvenc_worker.process_session(session_dir, formatted_name)
        else:
            print(i18n.tr("[i] No se descargaron segmentos reales en {name}, limpiando carpeta temporal.",
                          name=formatted_name))
            if session_dir.exists():
                shutil.rmtree(session_dir, ignore_errors=True)


async def main():
    parser = argparse.ArgumentParser(description="Graba un stream pasando directamente su enlace.")
    parser.add_argument("urls", nargs="+", help="Uno o más enlaces de sala")
    parser.add_argument(
        "-w",
        "--wait",
        action="store_true",
        help="Espera en bucle hasta que el canal se conecte si está offline",
    )
    args = parser.parse_args()

    config_mgr = ConfigManager("config.yaml")
    nvenc_worker = NvencWorker(config_mgr.data)

    tasks = [run_for_url(u, config_mgr, nvenc_worker, wait_if_offline=args.wait) for u in args.urls]
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(i18n.tr("\n[i] Proceso interrumpido por el usuario."))
