# core/telegram.py
"""Control por Telegram: un bot propio que responde a órdenes desde el móvil.

Solo se atienden mensajes del chat configurado (`telegram_chat_id`); si está
vacío, el bot responde a cualquier chat (útil al principio, para descubrir el
id propio con /start). El token lo da @BotFather.
"""
import asyncio

import aiohttp

API = "https://api.telegram.org/bot{token}/{method}"
HELP = (
    "StreamRecorder\n"
    "/estado — vigilancia, grabaciones y cola\n"
    "/grabar — inicia la vigilancia\n"
    "/parar — pausa la vigilancia\n"
    "/cola — renders en cola\n"
    "/modelos — cuántos canales se vigilan\n"
    "/ayuda — esta lista"
)


def handle_command(text: str, session_mgr) -> str:
    """Respuesta a un mensaje: orden conocida o ayuda. No hace red (fácil de probar)."""
    cmd = (text or "").strip().split()[0].lower().lstrip("/") if (text or "").strip() else ""
    cmd = cmd.split("@")[0]
    active = session_mgr.active_count()
    if cmd in ("estado", "status"):
        state = "en marcha" if session_mgr.recording_enabled else "parada"
        note = f"\n{getattr(session_mgr, 'schedule_paused', None)}" if getattr(session_mgr, "schedule_paused", None) else ""
        return f"Vigilancia {state} · {active} grabación(es) activa(s){note}"
    if cmd in ("grabar", "start", "record"):
        if session_mgr.recording_enabled:
            return "La vigilancia ya está en marcha."
        session_mgr.start_recording()
        return "Vigilancia y grabación iniciadas."
    if cmd in ("parar", "stop", "pausa", "pause"):
        if not session_mgr.recording_enabled:
            return "La vigilancia ya estaba parada."
        session_mgr.stop_recording()
        return "Vigilancia parada: las grabaciones en curso se cierran y se encolan."
    if cmd in ("cola", "queue"):
        q = session_mgr.render_queue
        return f"Cola de render: {q.qsize() if q is not None else 0} vídeo(s)."
    if cmd in ("modelos", "models"):
        return f"{int(getattr(session_mgr, 'watching_count', 0) or 0)} canal(es) en vigilancia."
    return HELP


async def _call(session: aiohttp.ClientSession, token: str, method: str, **params) -> dict:
    try:
        async with session.post(
            API.format(token=token, method=method), json=params,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            doc = await resp.json(content_type=None)
            return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


async def telegram_loop(config_mgr, session_mgr, http_session: aiohttp.ClientSession,
                        stop_event: asyncio.Event) -> None:
    """Long polling de getUpdates; cada orden se contesta en el mismo chat."""
    offset = 0
    while not stop_event.is_set():
        settings = config_mgr.data["settings"]
        token = str(settings.get("telegram_bot_token") or "").strip()
        allowed = str(settings.get("telegram_chat_id") or "").strip()
        if not token:
            await asyncio.sleep(10)
            continue
        try:
            async with http_session.get(
                API.format(token=token, method="getUpdates"),
                params={"timeout": 25, "offset": offset},
                timeout=aiohttp.ClientTimeout(total=40),
            ) as resp:
                doc = await resp.json(content_type=None) or {}
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(5)
            continue
        if not isinstance(doc, dict) or not doc.get("ok"):
            # Token inválido o Telegram caído: no machacar la API
            await asyncio.sleep(15)
            continue
        for update in doc.get("result") or []:
            try:
                offset = max(offset, int(update.get("update_id", 0)) + 1)
            except (TypeError, ValueError):
                continue
            message = update.get("message") or update.get("channel_post") or {}
            text = str(message.get("text") or "").strip()
            chat_id = str((message.get("chat") or {}).get("id") or "")
            if not text or not chat_id:
                continue
            if allowed and chat_id != allowed:
                reply = f"No autorizado en este chat (id: {chat_id})."
            else:
                reply = handle_command(text, session_mgr)
            await _call(http_session, token, "sendMessage", chat_id=chat_id, text=reply)
