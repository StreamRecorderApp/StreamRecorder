"""API JSON + eventos en directo (SSE) del motor, para la app de escritorio nueva (Tauri).

Reutiliza la lógica del panel web (web_panel.py) para no duplicarla. Solo escucha en 127.0.0.1
y solo acepta peticiones con Origin de la propia app (o sin Origin), para que ninguna web abierta
en el navegador pueda manejar el programa.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import time
from pathlib import Path
from typing import Any

import aiohttp
from aiohttp import web

import web_panel as wp
from core import library, log_buffer, models_store, profiles, system_utils
from core.config_manager import ConfigManager, bundled_ffmpeg
from core.nvenc_worker import CODECS
from core.session_manager import SessionManager

# Orígenes permitidos: WebView de Tauri en Windows y el servidor de desarrollo de Vite
ALLOWED_ORIGINS = {
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
}
_PROTECTED_PREFIXES = ("/api/", "/library/", "/thumb/", "/cleanup/")


@web.middleware
async def origin_guard(request: web.Request, handler):
    origin = request.headers.get("Origin")
    protected = request.path.startswith(_PROTECTED_PREFIXES)
    if protected and origin and origin not in ALLOWED_ORIGINS:
        if request.method != "GET" or request.path.startswith("/api/"):
            raise web.HTTPForbidden(text="Origen no permitido")
    if request.method == "OPTIONS" and protected:
        resp = web.Response(status=204)
    else:
        resp = await handler(request)
    if protected and origin in ALLOWED_ORIGINS:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Range"
        resp.headers["Access-Control-Expose-Headers"] = "Content-Range, Content-Length, Accept-Ranges"
    return resp


def register_api(
    app: web.Application,
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    render_queue: asyncio.Queue,
) -> None:
    app.middlewares.append(origin_guard)
    listeners: set[asyncio.Queue] = set()
    closing = asyncio.Event()  # al cerrar el motor, se cortan las conexiones de eventos

    def broadcast(event: str, data: Any) -> None:
        for q in list(listeners):
            try:
                q.put_nowait((event, data))
            except asyncio.QueueFull:
                pass

    loop_ref: list[asyncio.AbstractEventLoop] = []

    def on_notify(title: str, message: str) -> None:
        # puede llamarse desde otros hilos: se pasa al bucle de asyncio
        payload = {"title": title, "message": message, "time": time.time()}
        if loop_ref:
            loop_ref[0].call_soon_threadsafe(broadcast, "notify", payload)

    session_mgr.notify_listeners.append(on_notify)

    async def _on_startup(_app):
        loop_ref.append(asyncio.get_running_loop())

    app.on_startup.append(_on_startup)

    # ------------------------------------------------------------------ estado
    _hist_paths: dict[str, str | None] = {}

    async def build_state() -> dict:
        config_mgr.reload()
        paths = config_mgr.data["paths"]
        st = config_mgr.data["settings"]
        temp_root = Path(paths["temp_dir"])
        output_dir = Path(paths["output_dir"])
        wp._OUTPUT_DIR_FOR_HISTORY[:] = [output_dir]
        ffmpeg_bin = wp._resolve_ffmpeg_bin(config_mgr)
        ffprobe_bin = wp._resolve_ffprobe_bin(ffmpeg_bin)
        active_keys = [k for k, t in session_mgr.active_sessions.items() if not t.done()]
        bucket = int(time.time() // 20)

        # Grabaciones en curso + miniaturas
        rows = await asyncio.to_thread(wp._collect_active_sessions, temp_root, session_mgr)
        thumbs = await asyncio.gather(*[
            wp._ensure_session_thumb(temp_root, r["name"], ffmpeg_bin, min_age_sec=20.0) for r in rows
        ])
        active = []
        thumb_by_session = {}
        for r, t in zip(rows, thumbs):
            url = f"/thumb/{wp.quote(r['name'])}?t={bucket}" if t is not None and t.exists() else None
            if url:
                thumb_by_session[r["name"]] = url
            active.append({
                "name": r["name"], "media": r["media"], "mb": float(r["mb"]),
                "age": round(r["age"], 1), "thumb": url,
            })

        # Modelos
        store = models_store.get_store()
        store.reload_if_changed()
        models = []
        for m in store.all():
            key = m.key
            state = wp._model_state(session_mgr, key, active_keys)
            thumb = None
            if state == "Grabando":
                latest = wp._find_latest_session_for_model(rows, m.platform, m.username)
                thumb = thumb_by_session.get(latest) if latest else None
            models.append({
                "key": key, "platform": m.platform, "user": m.username, "source": "models.yaml",
                "state": state, "paused": not m.enabled, "notify": m.notify,
                "focus": key in session_mgr.state.focus_models,
                "priority": m.priority,
                "reason": session_mgr.unrecordable.get(key), "thumb": thumb,
            })

        # Render
        total_q, items = await wp._extract_nvenc_progress(session_mgr, render_queue, temp_root, ffprobe_bin)
        # Ruta de cada vídeo del historial: se calcula una vez y en otro hilo (el disco de
        # grabaciones puede ser mecánico y tardar segundos en responder mientras escribe)
        hist = list(session_mgr.render_history)
        missing = [h.get("path") for h in hist if h.get("path") and h.get("path") not in _hist_paths]
        if missing:
            found = await asyncio.to_thread(lambda: {p: wp._history_rel_path(p) for p in missing})
            _hist_paths.update(found)
        history = [{**{k: v for k, v in h.items() if k != "path"}, "p": _hist_paths.get(h.get("path"))} for h in hist]
        try:
            pending_merge = len(json.loads((temp_root / ".render_candidates.json").read_text(encoding="utf-8")))
        except Exception:
            pending_merge = 0

        # Disco
        min_free = float(st.get("min_free_gb", 20))
        disks, seen_drives = [], set()
        for label, key in (("Grabaciones", "output_dir"), ("Temporales", "temp_dir")):
            path = paths.get(key)
            drive = system_utils.drive_label(path) if path else None
            if not path or drive in seen_drives:
                continue
            seen_drives.add(drive)
            gb = await asyncio.to_thread(system_utils.free_gb, path)  # el disco puede tardar si está ocupado
            level = "ok" if gb is None else ("low" if min_free > 0 and gb < min_free else ("warn" if gb < min_free * 2 else "ok"))
            disks.append({"drive": drive, "label": label, "free_gb": gb, "level": level})

        return {
            "recording": {
                "enabled": bool(session_mgr.recording_enabled),
                "active_count": len(active_keys),
                "total_models": len(models),
                "focus": sorted(session_mgr.state.focus_models),
                "limit": int(float(st.get("max_concurrent_recordings", 0) or 0)),
                "waiting": len(getattr(session_mgr, "waiting_limit", ())),
                "disk_warning": session_mgr.disk_warning,
            },
            "active": active,
            "models": models,
            "render": {
                "queue_count": total_q,
                "items": items,
                "history": history,
                "pending_merge": pending_merge,
                "merge_gap_minutes": float(st.get("merge_gap_minutes", 10)),
                "min_recording_seconds": float(st.get("min_recording_seconds", 60)),
            },
            "disks": disks,
            "log_errors": log_buffer.error_count(),
        }

    async def get_state(request: web.Request) -> web.Response:
        return web.json_response(await build_state())

    async def events(request: web.Request) -> web.StreamResponse:
        """Eventos en directo: 'state' cuando cambia algo y 'notify' para los avisos."""
        resp = web.StreamResponse(headers={
            "Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
        })
        origin = request.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            resp.headers["Access-Control-Allow-Origin"] = origin
        await resp.prepare(request)
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        listeners.add(q)
        last_json = None
        last_send = 0.0
        try:
            while not closing.is_set():
                state_json = json.dumps(await build_state(), ensure_ascii=False, default=str)
                now = time.time()
                if state_json != last_json:
                    await resp.write(f"event: state\ndata: {state_json}\n\n".encode("utf-8"))
                    last_json, last_send = state_json, now
                elif now - last_send > 15:
                    await resp.write(b": ping\n\n")  # mantiene viva la conexión
                    last_send = now
                # esperar a un aviso o al siguiente ciclo (1,5 s)
                try:
                    event, data = await asyncio.wait_for(q.get(), timeout=1.5)
                    payload = json.dumps(data, ensure_ascii=False, default=str)
                    await resp.write(f"event: {event}\ndata: {payload}\n\n".encode("utf-8"))
                except asyncio.TimeoutError:
                    pass
        except (ConnectionResetError, asyncio.CancelledError, RuntimeError):
            pass
        finally:
            listeners.discard(q)
        return resp

    # ------------------------------------------------------------------ acciones
    async def body(request: web.Request) -> dict:
        try:
            data = await request.json()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def ok(msg: str = "", **extra) -> web.Response:
        return web.json_response({"ok": True, "msg": msg, **extra})

    def fail(msg: str) -> web.Response:
        return web.json_response({"ok": False, "msg": msg})

    async def recording(request: web.Request) -> web.Response:
        action = (await body(request)).get("action")
        if action == "start":
            session_mgr.start_recording()
            print("[~] Vigilancia y grabación INICIADAS desde la app.")
            return ok("Vigilancia y grabación iniciadas.")
        if action == "stop":
            n = session_mgr.active_count()
            session_mgr.stop_recording()
            print(f"[~] Vigilancia y grabación DETENIDAS desde la app ({n} grabación(es) cortadas).")
            return ok("Vigilancia detenida." + (f" {n} grabación(es) cerrándose; pasarán a la cola de render." if n else ""))
        return fail("Acción desconocida.")

    async def model_action(request: web.Request) -> web.Response:
        d = await body(request)
        plat, user, action = str(d.get("platform", "")).strip(), str(d.get("username", "")).strip(), d.get("action")
        if action == "focus_clear":
            session_mgr.state.clear_focus()
            if getattr(session_mgr, "wake_event", None) is not None:
                session_mgr.wake_event.set()
            return ok("Modo solo desactivado: se vuelven a vigilar todos.")
        if not plat or not user:
            return fail("Falta la plataforma o el usuario.")
        key = f"{plat.lower()}::{user.lower()}"
        if action == "pause":
            paused = not models_store.get_store().toggle_enabled(key)
            return ok(f"{user} ({plat}) pausado." if paused else f"{user} ({plat}) se vuelve a vigilar.", paused=paused)
        if action == "focus":
            on = session_mgr.state.toggle_focus(key)
            if getattr(session_mgr, "wake_event", None) is not None:
                session_mgr.wake_event.set()
            n = len(session_mgr.state.focus_models)
            if on:
                return ok(f"Modo solo: se vigila únicamente a {user}" + (f" y {n - 1} más." if n > 1 else "."), focus=on)
            return ok(f"{user} sale del modo solo." + ("" if n else " Se vuelven a vigilar todos."), focus=on)
        if action == "priority":
            try:
                v = models_store.get_store().set_priority(key, int(d.get("value", 1)))
            except (TypeError, ValueError):
                return fail("Prioridad no válida.")
            if getattr(session_mgr, "wake_event", None) is not None:
                session_mgr.wake_event.set()
            label = {2: "alta", 1: "normal", 0: "baja"}[v]
            return ok(f"{user}: prioridad {label}.", priority=v)
        if action == "notify":
            on = models_store.get_store().toggle_notify(key)
            return ok(f"Te avisaré cuando {user} ({plat}) se conecte." if on else f"Aviso desactivado para {user}.", notify=on)
        if action == "remove":
            removed = wp._remove_model_everywhere(plat, user)
            session_mgr.state.forget(key)
            if not removed:
                return fail(f"No se encontró {user} ({plat}) en la lista.")
            return ok(f"Quitado {user} ({plat}) de {' y '.join(removed)}.")
        return fail("Acción desconocida.")

    async def model_add(request: web.Request) -> web.Response:
        d = await body(request)
        raw = str(d.get("raw", "")).strip()
        fallback = str(d.get("platform", "Chaturbate")).strip() or "Chaturbate"
        if not raw:
            return fail("Introduce un enlace o nombre de usuario.")
        parsed = wp._parse_url_fn()(raw) if ("." in raw or "/" in raw) else (fallback, raw.lstrip("@"))
        if not parsed or not parsed[1]:
            return fail("No se pudo interpretar la plataforma o el usuario.")
        plat, user = parsed[0].strip(), parsed[1].strip()
        existing = wp._find_existing_entry(plat, user)
        if existing:
            return fail(f"{user} ({plat}) ya está en {existing}.")
        models_store.get_store().add(plat, user)
        session_mgr.wake_event.set()  # comprobarlo ya, sin esperar al intervalo
        return ok(f"Añadido {user} ({plat}).")

    async def recover_temp(request: web.Request) -> web.Response:
        added = await wp.recover_orphan_temp_sessions(config_mgr, session_mgr, render_queue, idle_seconds=5.0)
        return ok(f"Encoladas {len(added)} sesiones para renderizar." if added else "No hay sesiones temporales pendientes.")

    async def get_settings(request: web.Request) -> web.Response:
        config_mgr.reload()
        return web.json_response({
            "settings": config_mgr.data["settings"],
            "paths": config_mgr.data["paths"],
            "codecs": list(CODECS.keys()),
            "ffmpeg_bundled": bundled_ffmpeg(),
        })

    async def post_settings(request: web.Request) -> web.Response:
        d = await body(request)
        # JSON -> mapping de formulario: las casillas falsas no se envían
        form = {k: v for k, v in d.items() if v is not False and v is not None}
        msg, warnings = wp.apply_settings_mapping(config_mgr, form, manage_autostart=False)
        return web.json_response({"ok": not warnings, "msg": msg, "warnings": warnings})

    async def notify_test(request: web.Request) -> web.Response:
        session_mgr.notify("StreamRecorder", "Así se verán los avisos.")
        return ok("Aviso de prueba enviado.")

    async def get_log(request: web.Request) -> web.Response:
        try:
            limit = max(1, min(800, int(request.query.get("limit", "400"))))
        except ValueError:
            limit = 400
        lines = [{"t": t, "level": lv, "text": tx} for t, lv, tx in reversed(log_buffer.recent(limit))]
        return web.json_response({"lines": lines, "errors": log_buffer.error_count()})

    async def shutdown(request: web.Request) -> web.Response:
        """Cierre ordenado pedido por la app: cierra grabaciones (se encolan) y corta los renders."""
        import main as _main
        _main.RUNTIME["fast_exit"] = True
        closing.set()
        for q in list(listeners):
            q.put_nowait(("bye", {}))  # despierta las conexiones de eventos para que terminen
        fn = _main.RUNTIME.get("request_shutdown")
        if callable(fn):
            asyncio.get_running_loop().call_later(0.2, fn)
        return ok("Cerrando el motor.")

    live_proxies: dict[str, dict] = {}  # token -> {connector, url (variante), key, easy?}

    async def easy_playlist(request: web.Request) -> web.Response:
        """HLS local con los fragmentos que va dejando la captura EasyStream de una sala."""
        e = live_proxies.get(request.match_info["tok"])
        if not e or not e.get("easy"):
            raise web.HTTPNotFound()
        sdir = session_mgr.session_dirs.get(e["key"])
        if not sdir:
            raise web.HTTPNotFound()
        video = Path(sdir) / "video"
        init = video / "000000_init.mp4"
        key_file = video / "000000_key.bin"
        # Al abrir el visor puede que aún no haya fragmentos: espera unos segundos
        for _ in range(20):
            segs = sorted(video.glob("*.m4s")) if video.exists() else []
            if init.exists() and segs:
                break
            await asyncio.sleep(0.5)
        else:
            raise web.HTTPServiceUnavailable()
        window = segs[-8:]
        first = int(window[0].stem)
        base = f"{request.url.origin()}/api/live/easy/{request.match_info['tok']}"
        lines = [
            "#EXTM3U",
            "#EXT-X-VERSION:7",
            "#EXT-X-TARGETDURATION:2",
            f"#EXT-X-MEDIA-SEQUENCE:{first}",
            f'#EXT-X-MAP:URI="{base}/init.mp4"',
        ]
        if key_file.exists():
            lines.append(f'#EXT-X-KEY:METHOD=SAMPLE-AES,URI="{base}/key.bin"')
        for seg in window:
            lines += ["#EXTINF:2.0,", f"{base}/{int(seg.stem)}.m4s"]
        return web.Response(text="\n".join(lines) + "\n",
                            content_type="application/vnd.apple.mpegurl",
                            headers={"Cache-Control": "no-store"})

    async def easy_file(request: web.Request) -> web.Response:
        """Inicio, clave o fragmento de una captura EasyStream para el visor en directo."""
        e = live_proxies.get(request.match_info["tok"])
        if not e or not e.get("easy"):
            raise web.HTTPNotFound()
        sdir = session_mgr.session_dirs.get(e["key"])
        if not sdir:
            raise web.HTTPNotFound()
        video = Path(sdir) / "video"
        name = request.match_info["name"]
        if name == "init.mp4":
            path, ctype = video / "000000_init.mp4", "video/mp4"
        elif name == "key.bin":
            key_file = video / "000000_key.bin"
            if not key_file.exists():
                raise web.HTTPNotFound()
            try:
                body = bytes.fromhex(key_file.read_text().strip())
            except ValueError:
                raise web.HTTPNotFound()
            return web.Response(body=body, content_type="application/octet-stream",
                                headers={"Cache-Control": "no-store"})
        else:
            stem, _, ext = name.partition(".")
            if not stem.isdigit() or ext != "m4s":
                raise web.HTTPNotFound()
            path, ctype = video / f"{int(stem):06d}.m4s", "video/mp4"
        if not path.exists():
            raise web.HTTPNotFound()
        return web.Response(body=await asyncio.to_thread(path.read_bytes), content_type=ctype,
                            headers={"Cache-Control": "no-store"})

    def _proxy_urls(tok: str, playlist: str, base: str, origin: str) -> str:
        """Cambia las direcciones de la lista por las del proxy del motor.

        El navegador no puede poner cabeceras como Referer en un <video>, así que la lista,
        la clave y los segmentos los pide el motor, que sí las manda.
        """
        import base64
        import re
        from urllib.parse import urljoin

        e = live_proxies[tok]
        allowed: dict[str, None] = e.setdefault("urls", {})

        def wrap(uri: str, ext: str) -> str:
            # ffmpeg solo acepta segmentos con una extensión multimedia conocida: la del proxy
            # es fija aunque la real venga sin extensión.
            absolute = urljoin(base, uri)
            allowed[absolute] = None
            if len(allowed) > 2000:
                allowed.pop(next(iter(allowed)))
            encoded = base64.urlsafe_b64encode(absolute.encode()).decode().rstrip("=")
            return f"{origin}/api/live/seg/{tok}/s{ext}?u={encoded}"

        out: list[str] = []
        for raw in playlist.splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith(("#EXT-X-KEY", "#EXT-X-MAP")):
                m = re.search(r'URI="([^"]+)"', line)
                if m:
                    ext = ".mp4" if line.startswith("#EXT-X-MAP") else ".bin"
                    line = line.replace(m.group(0), f'URI="{wrap(m.group(1), ext)}"')
                out.append(line)
            elif line.startswith("#"):
                out.append(line)
            else:
                out.append(wrap(line, ".mp4"))
        return "\n".join(out) + "\n"

    async def live_hls(request: web.Request) -> web.Response:
        """Lista HLS en directo servida por el motor, con todos sus enlaces pasados por el proxy."""
        from urllib.parse import urlparse
        e = live_proxies.get(request.match_info["tok"])
        if not e or e["key"] not in session_mgr.live_urls:
            raise web.HTTPNotFound()
        conn, url = e["connector"], e["url"]
        pu = urlparse(url)
        headers = {**conn.headers, "Referer": f"{pu.scheme}://{pu.netloc}/", "Origin": f"{pu.scheme}://{pu.netloc}"}
        for _ in range(15):  # al empezar puede dar el anuncio unos segundos
            try:
                async with conn.session.get(url, headers=headers, timeout=10) as resp:
                    text = await resp.text() if resp.status == 200 else ""
            except Exception:
                text = ""
            if text and "#EXT-X-STREAM-INF" in text:
                # Lista maestra: pasar a la mejor variante y seguir con ella
                variant, _audio = await conn._resolve_playlists(url)
                if variant and variant != url:
                    e["url"] = url = variant
                await asyncio.sleep(0.5)
                continue
            out = conn.live_rewrite(text, url) if text else None
            if out:
                out = _proxy_urls(request.match_info["tok"], out, url, request.url.origin())
                return web.Response(text=out, content_type="application/vnd.apple.mpegurl",
                                    headers={"Cache-Control": "no-store"})
            await asyncio.sleep(1)
        raise web.HTTPServiceUnavailable()

    async def live_seg(request: web.Request) -> web.StreamResponse:
        """Reenvía un segmento (o la clave) del directo con las cabeceras de la plataforma.

        El segmento de AmateurTV es el directo entero y no termina nunca: se va pasando lo
        que llega y se corta cuando el reproductor se desconecta.
        """
        import base64
        from urllib.parse import urlparse
        e = live_proxies.get(request.match_info["tok"])
        if not e or e["key"] not in session_mgr.live_urls:
            raise web.HTTPNotFound()
        try:
            raw = request.query.get("u", "")
            u = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        except (ValueError, UnicodeDecodeError):
            raise web.HTTPBadRequest()
        if u not in e.get("urls", {}):
            raise web.HTTPForbidden()
        conn = e["connector"]
        pu = urlparse(u)
        headers = {**conn.headers, "Referer": f"{pu.scheme}://{pu.netloc}/", "Origin": f"{pu.scheme}://{pu.netloc}"}
        async with conn.session.get(u, headers=headers, timeout=aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=60)) as resp:
            if resp.status != 200:
                raise web.HTTPBadGateway()
            response = web.StreamResponse(headers={
                "Content-Type": resp.headers.get("Content-Type") or "application/octet-stream",
                "Cache-Control": "no-store",
            })
            await response.prepare(request)
            try:
                async for chunk in resp.content.iter_chunked(65536):
                    await response.write(chunk)
            except (ConnectionError, asyncio.CancelledError):
                # El reproductor se ha desconectado (cambio de canal o cierre del visor)
                return response
            try:
                await response.write_eof()
            except ConnectionError:
                pass
            return response

    async def live(request: web.Request) -> web.Response:
        """Dirección en directo de una grabación en curso (por nombre de sesión), para el reproductor."""
        name = request.query.get("name", "")
        for key, sdir in list(session_mgr.session_dirs.items()):
            if Path(sdir).name == name and key in session_mgr.live_urls:
                url, headers, connector = session_mgr.live_urls[key]
                h = {k.lower(): v for k, v in headers.items()}
                plat, _, user = key.partition("::")
                # Chaturbate da enlaces de un solo uso (el grabador ya gastó el suyo): se pide uno nuevo
                try:
                    fresh = await asyncio.wait_for(connector.get_stream_url(user), timeout=12)
                    if fresh:
                        url = fresh
                except Exception as exc:
                    print(f"[i] Ver en directo: no se pudo pedir un enlace nuevo para {user} ({exc}); se usa el de la grabación")
                if not url:
                    return web.json_response({"ok": False, "msg": "No se pudo obtener el enlace del directo."})
                # EasyStream no es HLS: el motor sirve la captura en curso como HLS local
                if url.startswith("easystream://"):
                    tok = secrets.token_urlsafe(12)
                    live_proxies[tok] = {"connector": connector, "url": url, "key": key, "easy": True}
                    while len(live_proxies) > 24:
                        live_proxies.pop(next(iter(live_proxies)))
                    return web.json_response({
                        "ok": True, "url": f"{request.url.origin()}/api/live/easy/{tok}.m3u8",
                        "user": user, "platform": plat, "user_agent": "", "referrer": "", "headers": [],
                    })
                # El motor sirve la lista y los segmentos: el navegador no puede mandar
                # cabeceras como Referer, y algunas plataformas las exigen.
                tok = secrets.token_urlsafe(12)
                live_proxies[tok] = {"connector": connector, "url": url, "key": key, "urls": {}}
                while len(live_proxies) > 24:
                    live_proxies.pop(next(iter(live_proxies)))
                url = f"{request.url.origin()}/api/live/hls/{tok}.m3u8"
                return web.json_response({
                    "ok": True, "url": url, "user": user, "platform": plat,
                    "user_agent": h.get("user-agent", ""), "referrer": h.get("referer", ""),
                    "headers": [f"{k}: {v}" for k, v in headers.items() if k.lower() not in ("user-agent", "referer")],
                })
        return web.json_response({"ok": False, "msg": "Esa grabación ya no está en directo."})

    # ------------------------------------------------------------------ perfil público de la modelo
    def _split_model(request: web.Request) -> tuple[str, str]:
        key = request.query.get("model", "")
        plat, _, user = key.partition("::")
        # el usuario con sus mayúsculas (Stripchat las distingue) si la app lo manda
        u = request.query.get("user", "")
        return plat.lower(), (u if u and u.lower() == user.lower() else user)

    async def get_profile(request: web.Request) -> web.Response:
        import main as _main
        plat, user = _split_model(request)
        res = await profiles.get_profile(_main.RUNTIME.get("connectors") or {}, plat, user,
                                         refresh=request.query.get("refresh") == "1")
        return web.json_response(res)

    async def get_avatar(request: web.Request) -> web.StreamResponse:
        plat, user = _split_model(request)
        if not profiles.VALID_USER.match(user or ""):
            raise web.HTTPNotFound()
        f = profiles.avatar_file(plat, user)
        if not f:
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Cache-Control": "max-age=3600",
                                           "Content-Type": profiles.image_mime(f)})

    async def get_avatars(request: web.Request) -> web.Response:
        return web.json_response({"keys": profiles.avatar_keys()})

    async def ping(request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "app": "StreamRecorder", "time": time.time()})

    # ------------------------------------------------------------------ actualizaciones
    # El actualizador de la app pide el manifiesto al motor: según el canal configurado
    # (Ajustes → General) devuelve el último release estable o la última beta publicada.
    UPDATE_REPO = "StreamRecorderApp/StreamRecorder"
    UPDATE_STABLE = f"https://github.com/{UPDATE_REPO}/releases/latest/download/latest.json"
    UPDATE_RELEASES = f"https://api.github.com/repos/{UPDATE_REPO}/releases?per_page=30"

    async def _fetch_json(session: aiohttp.ClientSession, url: str):
        async with session.get(url, headers={"Accept": "application/json", "User-Agent": "StreamRecorder"}) as resp:
            if resp.status != 200:
                return None
            return await resp.json(content_type=None)

    async def update_manifest(request: web.Request) -> web.Response:
        config_mgr.reload()
        channel = str(config_mgr.data["settings"].get("update_channel", "stable")).lower()
        async with aiohttp.ClientSession() as session:
            manifest = None
            if channel == "beta":
                # Las betas son pre-lanzamientos: se coge la más nueva con su latest.json
                releases = await _fetch_json(session, UPDATE_RELEASES) or []
                for rel in releases:
                    if not isinstance(rel, dict) or rel.get("draft") or not rel.get("prerelease"):
                        continue
                    for asset in rel.get("assets") or []:
                        if asset.get("name") == "latest.json" and asset.get("browser_download_url"):
                            manifest = await _fetch_json(session, asset["browser_download_url"])
                            break
                    if manifest is not None:
                        break
            else:
                manifest = await _fetch_json(session, UPDATE_STABLE)
        if not isinstance(manifest, dict):
            raise web.HTTPNotFound()
        return web.json_response(manifest)

    app.router.add_get("/api/ping", ping)
    app.router.add_get("/api/updates/latest.json", update_manifest)
    app.router.add_get("/api/profile", get_profile)
    app.router.add_get("/api/profile/avatar", get_avatar)
    app.router.add_get("/api/profile/avatars", get_avatars)
    app.router.add_get("/api/live", live)
    app.router.add_get("/api/live/hls/{tok}.m3u8", live_hls)
    app.router.add_get("/api/live/seg/{tok}/{name}", live_seg)
    app.router.add_get("/api/live/easy/{tok}.m3u8", easy_playlist)
    app.router.add_get("/api/live/easy/{tok}/{name}", easy_file)
    app.router.add_get("/api/state", get_state)
    app.router.add_get("/api/events", events)
    app.router.add_get("/api/log", get_log)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_post("/api/settings", post_settings)
    app.router.add_post("/api/recording", recording)
    app.router.add_post("/api/model", model_action)
    app.router.add_post("/api/models/add", model_add)
    app.router.add_post("/api/recover-temp", recover_temp)
    app.router.add_post("/api/notify/test", notify_test)
    app.router.add_post("/api/shutdown", shutdown)
    # Las peticiones OPTIONS (preflight CORS) las responde origin_guard directamente.
