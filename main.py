import os as _os
_os.environ.setdefault("AIOHTTP_NOSENDFILE", "1")  # ver engine.py: vídeos > 2 GB
import asyncio
from collections import deque
from datetime import datetime
from pathlib import Path
import re
import shutil
from urllib.parse import urlparse
import aiohttp

from core.config_manager import ConfigManager, proxy_url
from core.nvenc_worker import NvencWorker, record_failed_render_attempt
from core.session_manager import SessionManager
from core.app_state import AppState, model_key
from core import models_store
from core import i18n
from core.names import valid_username, url_path_username
from core import profiles
from core.postprocess import PostProcessor, clean_model_key, parse_session_name
from core.schedule import schedule_state
from core.telegram import telegram_loop
from core.system_utils import drive_label, free_gb, lower_process_priority
from core import library, log_buffer, webhooks, auto_tags, posts
from core.url_safety import safe_remote_url
import time
from platforms import (
    AmateurTVPlatform,
    CamSodaPlatform,
    ChaturbatePlatform,
    StripchatPlatform,
)
from platforms.base import RateLimited, TransientPlatformError, quality_override
from web_panel import (
    cleanup_partial_renders,
    forget_orphan_dir,
    recover_orphan_temp_sessions,
    start_web_server,
)


# Referencias para el lanzador de escritorio (bandeja, avisos). Se rellenan en main().
RUNTIME: dict = {}


def describe_error(exc: BaseException) -> str:
    """Texto útil para el registro aunque la excepción no traiga mensaje."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return i18n.tr("la plataforma tardó demasiado en responder (se reintenta en la siguiente vuelta)")
    if isinstance(exc, aiohttp.ClientConnectionError):
        return i18n.tr("sin conexión con la plataforma ({kind}); se reintenta en la siguiente vuelta",
                       kind=type(exc).__name__)
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


CHATURBATE_POLL_INTERVAL = 2.5


def offline_backoff(interval: float, fails: int, *, platform: str = "",
                    model_count: int = 0, priority: int = 1) -> float:
    """Espera antes de recomprobar un modelo sin directo: 30 s, 60 s, 2 min... hasta 5 min.

    En Chaturbate cada comprobación ocupa ~2,5 s del host compartido. Si hay muchos
    modelos en la lista, el mínimo se adapta a una fracción del barrido completo y la
    prioridad de la modelo ajusta ese presupuesto: las prioritarias se reintentan antes.
    """
    base = max(30.0, interval)
    cap = 300.0
    if str(platform or "").lower() == "chaturbate":
        sweep = max(0.0, float(model_count)) * CHATURBATE_POLL_INTERVAL
        base = max(base, sweep)
        if int(priority) >= 2:
            base *= 0.75
        elif int(priority) <= 0:
            base *= 1.5
        base = max(30.0, base)
        cap = 600.0
    return min(cap, base * 2 ** max(0, fails - 1))


def parse_stream_url(raw_url: str) -> tuple[str, str] | None:
    """Extrae (platform_name, username) desde una URL de sala."""
    url = raw_url.strip()
    if not url or url.startswith("#"):
        return None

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
        username = url_path_username(parts)
        return ("Stripchat", username) if valid_username(username) else None
    if "amateur.tv" in host or "es.amateur" in host:
        username = url_path_username(parts)
        return ("AmateurTV", username) if valid_username(username) else None
    if "camsoda.com" in host:
        username = url_path_username(parts)
        return ("CamSoda", username) if valid_username(username) else None

    clean_domain = re.sub(r"\.[^.]+$", "", host)
    return (clean_domain.capitalize(), parts[0]) if valid_username(parts[0]) else None


_TARGETS_CACHE: dict = {"store": None, "rev": None, "targets": [], "counts": {}}


def load_targets() -> list[dict]:
    """Modelos vigilados, leídos de models.db (se recarga si se editó a mano).

    El bucle de sondeo lo pide varias veces por segundo: se reutiliza la lista hasta que
    cambia la base (alta/baja/cambio de ajustes), en vez de reconstruirla en cada vuelta.
    """
    store = models_store.get_store()
    store.reload_if_changed()
    revision = getattr(store, "revision", None)
    if revision is None:
        return [model.to_target() for model in store.enabled()]
    cache = _TARGETS_CACHE
    if cache["store"] is not store or cache["rev"] != revision:
        targets = [model.to_target() for model in store.enabled()]
        counts: dict[str, int] = {}
        for target in targets:
            key = str(target["platform"]).lower()
            counts[key] = counts.get(key, 0) + 1
        cache.update(store=store, rev=revision, targets=targets, counts=counts)
    return cache["targets"]


def _platform_counts(models: list[dict]) -> dict[str, int]:
    if models is _TARGETS_CACHE.get("targets"):
        return _TARGETS_CACHE["counts"]
    counts: dict[str, int] = {}
    for model in models:
        key = str(model["platform"]).lower()
        counts[key] = counts.get(key, 0) + 1
    return counts


def _count_recording_segments(session_dir: Path) -> int:
    """Cuenta los fragmentos reales de una sesión (se ejecuta en otro hilo)."""
    if not session_dir.exists():
        return 0
    count = 0
    try:
        for _root, _dirs, files in _os.walk(session_dir):
            for name in files:
                if "_init." in name:
                    continue
                if name.lower().endswith((".ts", ".mp4", ".m4s")):
                    count += 1
    except OSError:
        return 0
    return count


async def record_worker(
    platform_connector,
    model: dict,
    stream_url: str,
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    stop_event: asyncio.Event,
):
    username = model["username"]
    platform_name = model["platform"]
    temp_root = Path(config_mgr.data["paths"]["temp_dir"])
    temp_root.mkdir(parents=True, exist_ok=True)

    formatted_name = config_mgr.format_session_name(
        username=username,
        platform=platform_name,
        start_dt=datetime.now().astimezone(),
    )
    session_dir = temp_root / formatted_name
    key = SessionManager.make_key(username, platform_name)
    session_mgr.preempted_keys.discard(key)
    session_mgr.paused_keys.discard(key)
    session_mgr.session_dirs[key] = session_dir
    session_mgr.session_started[key] = time.time()
    session_mgr.live_urls[key] = (stream_url, dict(getattr(platform_connector, "headers", {}) or {}), platform_connector)

    print(i18n.tr("[+] Grabando: {name}", name=formatted_name))
    try:
        await platform_connector.record_stream(stream_url, session_dir, stop_event=stop_event)
    except asyncio.CancelledError:
        if key in session_mgr.preempted_keys:
            session_mgr.preempted_keys.discard(key)
            print(i18n.tr("[~] Grabación cerrada para dejar sitio a una modelo de más prioridad: {name}",
                          name=formatted_name))
        elif key in session_mgr.stalled_keys:
            # Cortada por el vigilante de atascos: se conserva lo grabado y se reconecta enseguida
            session_mgr.stalled_keys.discard(key)
            print(i18n.tr("[!] Grabación atascada, se cierra y se reintenta: {name}", name=formatted_name))
        elif key in session_mgr.paused_keys:
            # Pausada a mano desde la app: se conserva lo grabado y se renderiza
            session_mgr.paused_keys.discard(key)
            print(i18n.tr("[i] Grabación detenida (modelo en pausa): {name}", name=formatted_name))
        else:
            print(i18n.tr("[i] Grabación interrumpida al cerrar: {name}", name=formatted_name))
    except Exception as exc:
        print(i18n.tr("[!] Error durante la captura de {name}: {exc}", name=formatted_name, exc=exc))
    finally:
        session_mgr.session_dirs.pop(key, None)
        session_mgr.session_started.pop(key, None)
        session_mgr.live_urls.pop(key, None)
        session_mgr.recently_ended[key] = time.time()
        getattr(platform_connector, "media_urls", {}).pop(formatted_name, None)
        getattr(platform_connector, "media_variants", {}).pop(formatted_name, None)
        getattr(platform_connector, "media_secrets", {}).pop(formatted_name, None)

    # El barrido de miles de fragmentos va en otro hilo: hacerlo aquí congelaba el motor
    # varios segundos y abría huecos en todas las grabaciones a la vez.
    valid_count = await asyncio.to_thread(_count_recording_segments, session_dir)
    video_count = await asyncio.to_thread(
        _count_recording_segments, session_dir / "video")
    outcomes = getattr(platform_connector, "record_outcomes", None)
    outcome = ""
    if isinstance(outcomes, dict):
        outcome = str(outcomes.pop(formatted_name, "") or "")

    if outcome == "variant_upgraded":
        # El master de la plataforma ofreció una variante mejor al poco de empezar: se
        # descarta este arranque de baja calidad y se reintenta enseguida con la superior
        # (guardada como hint en el conector), sin dejar un clip corto duplicado.
        session_mgr.check_backoff[key] = time.time() + 1.0
        await asyncio.to_thread(shutil.rmtree, session_dir, ignore_errors=True)
    elif valid_count and video_count:
        # Sesión real: al terminar (o cortar por atasco) se puede volver a comprobar pronto.
        session_mgr.check_backoff.pop(key, None)
        session_mgr.check_failures.pop(key, None)
        session_mgr.master_failures.pop(key, None)
        print(i18n.tr("[>] Captura finalizada ({n} segs) -> Cola de render: {name}",
                      n=valid_count, name=formatted_name))
        await session_mgr.enqueue_render(session_dir, formatted_name)
    elif outcome == "link_expired":
        # El enlace caducó antes del primer segmento. El primer reintento es rápido (5 s)
        # porque un token de un solo uso se renueva enseguida; si se repite, la playlist
        # sigue devolviendo 403/404 y hay que dar un respiro creciente al modelo para no
        # crear una sesión nueva cada 5-8 s durante minutos.
        tries = session_mgr.master_failures.get(key, 0) + 1
        session_mgr.master_failures[key] = tries
        delay = 5.0 if tries <= 1 else min(300.0, 30.0 * (2 ** min(tries - 2, 4)))
        session_mgr.check_backoff[key] = time.time() + delay
        print(i18n.tr("[i] {name}: el enlace de la emisión había caducado; se reintentará en {secs} s",
                      name=formatted_name, secs=int(delay)))
        await asyncio.to_thread(shutil.rmtree, session_dir, ignore_errors=True)
    elif outcome == "master_not_found":
        # La lista maestra devuelve 404/410: la página puede tardar en reflejar el fin del
        # directo. Backoff creciente por modelo (30, 60, 120, 240, 300 s) para no entrar
        # en un bucle de sesiones nuevas cada 5 s.
        tries = session_mgr.master_failures.get(key, 0) + 1
        session_mgr.master_failures[key] = tries
        delay = min(300.0, 30.0 * (2 ** min(tries - 1, 4)))
        session_mgr.check_backoff[key] = time.time() + delay
        print(i18n.tr("[i] {name}: la lista de emisión devolvió HTTP 404; se reintentará en {secs} s",
                      name=formatted_name, secs=int(delay)))
        await asyncio.to_thread(shutil.rmtree, session_dir, ignore_errors=True)
    else:
        # Nada grabado: no reintentar en bucle (CDN que rechaza...); se da un respiro al
        # modelo y se vuelve a probar en unos minutos.
        session_mgr.check_backoff[key] = time.time() + 120
        print(i18n.tr("[i] Sin segmentos reales en {name}, limpiando temporal.", name=formatted_name))
        await asyncio.to_thread(shutil.rmtree, session_dir, ignore_errors=True)

    # Despertar DESPUÉS de fijar el backoff: así el bucle no crea otra sesión en la carrera
    # entre el final de una grabación y el cálculo de segmentos/backoff.
    session_mgr.wake_event.set()


def interleave_platforms(models: list[dict]) -> list[dict]:
    """Alterna plataformas para que ninguna espere detrás de otra en el barrido.

    Chaturbate limita las consultas (2,5 s cada una): sin esto, una modelo de AmateurTV que
    está al final de la lista podía tardar minutos en comprobarse. Se respeta el orden de
    cada plataforma (prioridad y recién grabadas primero).
    """
    groups: dict[str, list[dict]] = {}
    for m in models:
        groups.setdefault(str(m.get("platform", "")).lower(), []).append(m)
    queues = list(groups.values())
    out: list[dict] = []
    while queues:
        for q in list(queues):
            if not q:
                queues.remove(q)
                continue
            out.append(q.pop(0))
    return out


def busy_models(session_mgr: SessionManager, render_queue: asyncio.Queue, temp_root: Path) -> set[str]:
    """Modelos (clave normalizada) con algo pendiente: grabando, en cola, renderizando o temporal reciente."""
    busy = {clean_model_key(k) for k, t in session_mgr.active_sessions.items() if not t.done()}
    names = [str(e[1]) for e in list(getattr(render_queue, "_queue", [])) if isinstance(e, (tuple, list)) and len(e) >= 2]
    names += list(session_mgr.render_progress.keys())
    now = datetime.now().timestamp()
    if temp_root.exists():
        for d in temp_root.iterdir():
            v = d / "video"
            if d.is_dir() and v.exists() and now - v.stat().st_mtime < 600:
                names.append(d.name)
    for n in names:
        parsed = parse_session_name(n)
        if parsed:
            busy.add(parsed[0])
    return busy


MAX_RENDER_SLOTS = 4
_POST_LOCK: asyncio.Lock | None = None


def _post_lock() -> asyncio.Lock:
    global _POST_LOCK
    if _POST_LOCK is None:
        _POST_LOCK = asyncio.Lock()
    return _POST_LOCK


_POST_TASK: asyncio.Task | None = None


def schedule_postprocess(post: PostProcessor, session_mgr: SessionManager, render_queue: asyncio.Queue,
                         config_mgr: ConfigManager) -> None:
    """Lanza el posprocesado en segundo plano: no bloquea el puesto de render."""
    global _POST_TASK
    if _POST_TASK is not None and not _POST_TASK.done():
        return
    _POST_TASK = asyncio.create_task(run_postprocess(post, session_mgr, render_queue, config_mgr))


def render_slots(config_mgr: ConfigManager | None) -> int:
    """Renders simultáneos según Ajustes (1..MAX_RENDER_SLOTS)."""
    try:
        n = int(float((config_mgr.data["settings"] if config_mgr else {}).get("max_concurrent_renders", 2)))
    except (TypeError, ValueError):
        n = 2
    return max(1, min(MAX_RENDER_SLOTS, n))


async def run_postprocess(post: PostProcessor, session_mgr: SessionManager, render_queue: asyncio.Queue, config_mgr: ConfigManager) -> None:
    """Une cortes y descarta vídeos cortos de las cadenas que ya están cerradas."""
    lock = _post_lock()
    if lock.locked():
        return
    async with lock:
        await _run_postprocess(post, session_mgr, render_queue, config_mgr)


async def _run_postprocess(post: PostProcessor, session_mgr: SessionManager, render_queue: asyncio.Queue, config_mgr: ConfigManager) -> None:
    try:
        temp_root = Path(config_mgr.data["paths"]["temp_dir"])
        busy = await asyncio.to_thread(busy_models, session_mgr, render_queue, temp_root)
        watching = bool(getattr(session_mgr, "recording_enabled", True))
        finished = await asyncio.to_thread(post.finalize, busy, watching=watching)
        if finished and config_mgr.data["settings"].get("notify_on_render", False):
            for msg in finished:
                session_mgr.notify(i18n.tr("Vídeo listo"), msg, "view:render")
    except Exception as exc:
        print(i18n.tr("[!] Error en postproceso (unir/descartar): {exc}", exc=exc))


async def nvenc_consumer(
    worker: NvencWorker,
    queue: asyncio.Queue,
    stop_event: asyncio.Event,
    session_mgr: SessionManager | None = None,
    post: PostProcessor | None = None,
    config_mgr: ConfigManager | None = None,
    slot: int = 0,
):
    while not stop_event.is_set() or not queue.empty():
        if slot >= render_slots(config_mgr):
            # Puesto desactivado en Ajustes: espera (si se sube el número, se pone a trabajar solo)
            if stop_event.is_set():
                return
            await asyncio.sleep(2.0)
            continue
        try:
            session_dir, formatted_name = await asyncio.wait_for(queue.get(), timeout=1.0)
        except asyncio.TimeoutError:
            continue

        counted = False
        try:
            sdir_path = Path(session_dir) if session_dir else None
            if sdir_path:
                await asyncio.to_thread(cleanup_partial_renders, sdir_path)
            if session_mgr:
                session_mgr.mark_rendering(session_dir, formatted_name)
            if config_mgr:
                parsed = parse_session_name(formatted_name)
                overrides = models_store.get_store().get_settings(parsed[0]) if parsed else {}
                await asyncio.to_thread(worker.apply_settings, config_mgr.data, overrides)
            def on_progress(info: dict, name: str = formatted_name) -> None:
                if session_mgr and name in session_mgr.render_progress:
                    session_mgr.render_progress[name].update(info)

            ok = await worker.process_session(session_dir, formatted_name, on_progress=on_progress)
            if not ok and sdir_path:
                await asyncio.to_thread(record_failed_render_attempt, sdir_path)
                counted = True
            if session_mgr:
                info = session_mgr.render_progress.get(formatted_name, {})
                started = info.get("started_at") or time.time()
                out_path = await asyncio.to_thread(worker.output_path_for, formatted_name)
                try:
                    size_mb = await asyncio.to_thread(
                        lambda: out_path.stat().st_size / 1048576 if ok and out_path.exists() else None)
                except OSError:
                    size_mb = None
                session_mgr.add_render_entry({
                    "name": formatted_name,
                    "ok": bool(ok),
                    "video_secs": info.get("total"),
                    "render_secs": time.time() - started,
                    "finished": time.strftime("%H:%M"),
                    "codec": getattr(worker, "codec", "h264"),
                    "size_mb": size_mb,
                    "path": str(out_path) if ok else None,
                })
                await asyncio.to_thread(session_mgr.save_render_history)
            out_file = await asyncio.to_thread(worker.output_path_for, formatted_name)
            if ok and post and await asyncio.to_thread(out_file.exists):
                await asyncio.to_thread(post.register, out_file, formatted_name)
            # Tramos extra (la sesión cambió de resolución y se guardó en varios vídeos)
            for extra_path, extra_name in getattr(worker, "extra_outputs", {}).pop(formatted_name, []):
                if ok and post and await asyncio.to_thread(extra_path.exists):
                    await asyncio.to_thread(post.register, extra_path, extra_name)
                if ok and session_mgr:
                    try:
                        extra_mb = await asyncio.to_thread(
                            lambda: extra_path.stat().st_size / 1048576)
                    except OSError:
                        extra_mb = None
                    # También salen en «Terminados recientemente»: no basta con el vídeo principal.
                    session_mgr.add_render_entry({
                        "name": extra_name, "ok": True, "video_secs": None,
                        "render_secs": 0.0, "finished": time.strftime("%H:%M"),
                        "codec": getattr(worker, "codec", "h264"), "size_mb": extra_mb,
                        "path": str(extra_path),
                    })
            if ok and session_mgr:
                await asyncio.to_thread(session_mgr.save_render_history)
        except Exception as exc:
            # Un archivo bloqueado o desaparecido no debe matar el puesto de render:
            # la sesión queda en temporal y la recuperación de huérfanos la reintenta.
            # Los fallos de E/S del entorno (unidad desconectada, ffmpeg ausente, permisos)
            # son transitorios: no gastan intentos ni pueden llegar a borrar una grabación válida.
            if session_dir and not counted and not isinstance(exc, OSError):
                await asyncio.to_thread(record_failed_render_attempt, Path(session_dir))
            print(i18n.tr("[!] Error en el render de {name}: {exc}", name=formatted_name, exc=exc))
        finally:
            if session_mgr:
                session_mgr.unmark_rendering(formatted_name)
            forget_orphan_dir(session_dir)
            queue.task_done()

        if post and session_mgr and config_mgr:
            schedule_postprocess(post, session_mgr, queue, config_mgr)


async def nvenc_consumer_supervised(
    worker: NvencWorker,
    queue: asyncio.Queue,
    stop_event: asyncio.Event,
    session_mgr: SessionManager | None = None,
    post: PostProcessor | None = None,
    config_mgr: ConfigManager | None = None,
    slot: int = 0,
):
    """Mantiene vivo el puesto: si una excepción inesperada lo tumba, se vuelve a lanzar."""
    while True:
        try:
            await nvenc_consumer(worker, queue, stop_event, session_mgr=session_mgr, post=post,
                                 config_mgr=config_mgr, slot=slot)
            return
        except Exception as exc:
            print(i18n.tr("[!] Puesto de render {slot} reiniciado tras un error: {exc}", slot=slot, exc=exc))
            if stop_event.is_set() and queue.empty():
                return
            await asyncio.sleep(2.0)


async def orphan_recovery_loop(
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    render_queue: asyncio.Queue,
    stop_event: asyncio.Event,
    interval_sec: float = 45.0,
    post: PostProcessor | None = None,
):
    """Revisa periódicamente temporales huérfanos (p. ej. tras parar de golpe) y los encola a render."""
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=5.0)
        return
    except asyncio.TimeoutError:
        pass

    while not stop_event.is_set():
        try:
            added = await recover_orphan_temp_sessions(
                config_mgr=config_mgr,
                session_mgr=session_mgr,
                render_queue=render_queue,
                idle_seconds=25.0,
            )
            if added:
                print(i18n.tr("[Render] Recuperadas {n} sesión(es) de temporales: {names}",
                              n=len(added), names=", ".join(added)))
                # Las modelos de sesiones recuperadas tras un reinicio pasan primero en la
                # siguiente comprobación: es probable que sigan en directo.
                now_recovered = time.time()
                for session_name in added:
                    parsed = parse_session_name(session_name)
                    if parsed:
                        recovered_key = parsed[0]
                        session_mgr.recently_ended[recovered_key] = now_recovered
                        session_mgr.check_backoff.pop(recovered_key, None)
                        session_mgr.check_failures.pop(recovered_key, None)
        except Exception as exc:
            print(i18n.tr("[Render] Error al revisar temporales: {exc}", exc=exc))

        if post is not None:
            await run_postprocess(post, session_mgr, render_queue, config_mgr)

        if time.time() - getattr(orphan_recovery_loop, "_last_cleanup", 0) > 600:
            orphan_recovery_loop._last_cleanup = time.time()
            await run_cleanup(config_mgr)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_sec)
        except asyncio.TimeoutError:
            continue


def _avatar_pending_models(models: list, now: float, retry: dict[str, tuple[int, float]]) -> list:
    """Modelos a los que se puede intentar descargar la foto (solo plataformas con perfil)."""
    return [
        m for m in models
        if str(m.platform).lower() in profiles.FETCHERS
        and (not profiles.avatar_file(m.platform, m.username)
             or profiles.avatar_is_generic(m.platform, m.username))
        and retry.get(m.key, (0, 0.0))[1] <= now
    ]


def _media_pending_models(models: list, now: float,
                          retry: dict[str, tuple[int, float]]) -> list:
    """Escaneo en lote (un solo hilo) de perfiles/galerías pendientes, por prioridad."""
    pending: list[tuple[int, float, object]] = []
    for m in models:
        if str(m.platform).lower() not in profiles.FETCHERS:
            continue
        if retry.get(m.key, (0, 0.0))[1] > now:
            continue
        cached = profiles.cached(m.platform, m.username)
        if not profiles.media_wanted(m.platform, m.username, cached):
            continue
        pending.append((0 if not cached else 1, float((cached or {}).get("fetched_at") or 0.0), m))
    pending.sort(key=lambda x: (x[0], x[1]))
    return [m for _, _, m in pending]


MEDIA_LOOP_PACE = 5.0


async def avatar_loop(connectors: dict, stop_event: asyncio.Event, interval_sec: float = 300.0) -> None:
    """Descarga la foto de perfil de los modelos que aún no la tienen, de una en una.

    Va despacio a propósito: las plataformas (sobre todo Chaturbate) limitan las peticiones.
    """
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=10.0)
        return
    except asyncio.TimeoutError:
        pass

    retry: dict[str, tuple[int, float]] = {}  # clave -> (intentos, cuándo reintentar)
    while not stop_event.is_set():
        store = models_store.get_store()
        store.reload_if_changed()
        models = store.all()
        known = {m.key for m in models}
        retry = {k: v for k, v in retry.items() if k in known}
        now = time.time()
        pending = await asyncio.to_thread(_avatar_pending_models, models, now, dict(retry))
        for m in pending:
            if stop_event.is_set():
                return
            ok = False
            try:
                ok = await profiles.ensure_avatar(connectors, m.platform, m.username)
            except Exception as exc:
                print(i18n.tr("[!] No se pudo descargar la foto de {user}: {exc}",
                              user=m.username, exc=exc))
            if ok:
                retry.pop(m.key, None)
            else:
                # Sin foto disponible (por ejemplo, sala oculta sin estar en directo):
                # se reintenta cada vez más tarde en vez de cada pasada.
                tries = retry.get(m.key, (0, 0.0))[0] + 1
                delay = min(1800.0, 600.0 * (2 ** min(tries - 1, 6)))
                retry[m.key] = (tries, time.time() + delay)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=4.0)
            except asyncio.TimeoutError:
                pass

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_sec)
        except asyncio.TimeoutError:
            continue


async def media_loop(connectors: dict, stop_event: asyncio.Event,
                     interval_sec: float = 30.0, initial_delay: float = 30.0) -> None:
    """Descarga la galería pública de cada modelo que aún no la tenga, de una en una.

    Va en segundo plano: los modelos nuevos (sin ficha guardada) van primero y los fallos
    se reintentan cada vez más tarde para no castigar a las plataformas. El escaneo de
    perfiles/galerías pendientes se hace en lote (un hilo) y se reutiliza la lista hasta
    vaciarla o hasta que cambie la lista de modelos, en vez de reescanear todos en cada uno.
    """
    retry: dict[str, tuple[int, float]] = {}
    if initial_delay > 0:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=initial_delay)
            return
        except asyncio.TimeoutError:
            pass
    pending: deque = deque()
    known_keys: set[str] = set()
    next_scan = 0.0
    while not stop_event.is_set():
        store = models_store.get_store()
        store.reload_if_changed()
        models = store.all()
        keys = {m.key for m in models}
        if keys != known_keys:
            known_keys = keys
            pending = deque()
            next_scan = 0.0
        retry = {k: v for k, v in retry.items() if k in keys}
        now = time.time()
        if not pending and now >= next_scan:
            pending = deque(await asyncio.to_thread(_media_pending_models, models, now, dict(retry)))
            next_scan = time.time() + interval_sec

        m = None
        while pending:
            candidate = pending.popleft()
            if candidate.key not in known_keys:
                continue
            if retry.get(candidate.key, (0, 0.0))[1] > time.time():
                continue
            m = candidate
            break
        if m is not None:
            try:
                res = await profiles.get_profile(connectors, m.platform, m.username, refresh=True)
            except Exception as exc:
                res = {"ok": False, "msg": str(exc)}
            if res.get("ok") and not res.get("stale") and not res.get("media_pending"):
                retry.pop(m.key, None)
            else:
                tries = retry.get(m.key, (0, 0.0))[0] + 1
                delay = min(6 * 3600.0, 300.0 * (2 ** min(tries - 1, 6)))
                retry[m.key] = (tries, time.time() + delay)
            if res.get("ok") and not res.get("stale"):
                try:
                    auto_tags.set_tags(m.key, profiles.suggest_tags(res))
                except OSError as exc:
                    print(i18n.tr("[!] No se pudieron guardar las etiquetas de {user}: {exc}",
                                  user=m.username, exc=exc))
            if MEDIA_LOOP_PACE > 0:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=MEDIA_LOOP_PACE)
                except asyncio.TimeoutError:
                    pass
            continue

        wait = max(0.5, min(5.0, next_scan - time.time())) if next_scan > time.time() else 0.5
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=wait)
            return
        except asyncio.TimeoutError:
            continue


def _status_lines(temp_root: Path, current_dirs: list[Path], active_keys: list[str]) -> list[str]:
    lines = []
    if not active_keys:
        return lines
    # Carpetas reales de las grabaciones en curso; pueden estar en la carpeta temporal
    # anterior si se cambió el ajuste sin cerrar las sesiones abiertas.
    dirs = list(current_dirs)
    if not dirs and temp_root.exists():
        dirs = [d for d in temp_root.iterdir() if d.is_dir()]
    current_names = {d.name for d in current_dirs}
    for sdir in sorted(dirs, key=lambda p: p.name):
        if not sdir.is_dir() or sdir.name.startswith(("test_", ".")):
            continue
        if current_names:
            if sdir.name not in current_names:
                continue
        elif not any(k.split("::", 1)[-1] in sdir.name.lower() for k in active_keys):
            continue
        from web_panel import segment_stats
        v_segs, v_bytes, _ = segment_stats(sdir / "video")
        a_segs, a_bytes, _ = segment_stats(sdir / "audio")
        total_mb = (v_bytes + a_bytes) / 1048576
        audio_info = f" | {a_segs} audio segs" if a_segs else ""
        lines.append(f"  • {sdir.name}: {v_segs} segs{audio_info} ({total_mb:.1f} MB)")
    return lines


async def status_reporter(
    temp_root: Path,
    render_queue: asyncio.Queue,
    session_mgr: SessionManager,
    stop_event: asyncio.Event,
    interval: float = 30.0,
):
    """Imprime periódicamente el progreso de segmentos descargados y el estado de la cola de render."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            pass

        active_keys = [
            key for key, task in session_mgr.active_sessions.items() if not task.done()
        ]
        queued_renders = render_queue.qsize()

        if not active_keys and queued_renders == 0:
            continue

        now_str = datetime.now().strftime("%H:%M:%S")
        # Solo las grabaciones en curso (las de la cola ya se ven en la pestaña Renderizado);
        # contar sus trozos se hace en otro hilo para no frenar el motor.
        current_dirs = [Path(p) for p in getattr(session_mgr, "session_dirs", {}).values()]
        lines = await asyncio.to_thread(_status_lines, temp_root, current_dirs, active_keys)
        print(i18n.tr("\n--- Estado [{now}] | Grabando: {n} | Cola de render: {queued} ---",
                      now=now_str, n=len(active_keys), queued=queued_renders))
        for line in lines:
            print(line)
        print("--------------------------------------------------------------")


async def run_cleanup(config_mgr: ConfigManager) -> None:
    """Limpieza automática de vídeos antiguos / por espacio, según Ajustes (desactivada por defecto)."""
    st = config_mgr.data["settings"]
    days = float(st.get("cleanup_max_age_days", 0) or 0)
    gb = float(st.get("cleanup_max_gb_per_model", 0) or 0)
    if days <= 0 and gb <= 0:
        return
    try:
        plan = await asyncio.to_thread(
            library.cleanup_plan,
            Path(config_mgr.data["paths"]["output_dir"]),
            Path(config_mgr.data["paths"]["temp_dir"]),
            days, gb,
        )
        if plan:
            deleted, freed = await asyncio.to_thread(
                library.apply_cleanup,
                plan,
                Path(config_mgr.data["paths"]["output_dir"]),
                Path(config_mgr.data["paths"]["temp_dir"]),
            )
            print(i18n.tr("[-] Limpieza automática: {deleted} vídeo(s) borrados, {freed} GB liberados",
                          deleted=deleted, freed=f"{freed / 1024 ** 3:.1f}"))
    except Exception as exc:
        print(i18n.tr("[!] Error en la limpieza automática: {exc}", exc=exc))


async def stall_watchdog(session_mgr: SessionManager, config_mgr: ConfigManager, stop_event: asyncio.Event) -> None:
    """Corta las grabaciones que llevan demasiado sin recibir segmentos (se reabren solas)."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=15)
            return
        except asyncio.TimeoutError:
            pass
        limit = float(config_mgr.data["settings"].get("stall_seconds", 90) or 0)
        if limit <= 0:
            continue
        now = time.time()
        active = [
            (key, session_mgr.session_started.get(key, now), session_mgr.session_dirs.get(key))
            for key, task in list(session_mgr.active_sessions.items())
            if not task.done()
        ]

        def _last_activity(items: list[tuple[str, float, Path | None]]) -> dict[str, float]:
            result: dict[str, float] = {}
            for key, last, sdir in items:
                if sdir:
                    for sub in ("video", "audio"):
                        try:
                            last = max(last, (sdir / sub).stat().st_mtime)
                        except OSError:
                            pass
                result[key] = last
            return result

        last_by_key = await asyncio.to_thread(_last_activity, active)
        for key, last in last_by_key.items():
            if now - last <= limit:
                continue
            task = session_mgr.active_sessions.get(key)
            if task is None or task.done():
                continue
            print(i18n.tr("[!] Vigilante: {key} lleva {secs}s sin segmentos nuevos",
                          key=key.replace("::", " @ "), secs=f"{now - last:.0f}"))
            session_mgr.stalled_keys.add(key)
            task.cancel()


async def _wait_poll_interval(session_mgr: SessionManager, stop_event: asyncio.Event, interval: float) -> None:
    """Espera el intervalo, pero despierta antes si se cierra la app o se pulsa Iniciar/Detener."""
    session_mgr.wake_event.clear()
    stop_task = asyncio.ensure_future(stop_event.wait())
    wake_task = asyncio.ensure_future(session_mgr.wake_event.wait())
    try:
        await asyncio.wait({stop_task, wake_task}, timeout=interval, return_when=asyncio.FIRST_COMPLETED)
    finally:
        stop_task.cancel()
        wake_task.cancel()


# Cuántas comprobaciones de cada plataforma pueden ir a la vez. Chaturbate va de una en
# una porque su API bloquea si se piden demasiadas seguidas; el resto se paraleliza para
# que un modelo del final de la lista no espere minutos.
POLL_CONCURRENCY = {"chaturbate": 1, "stripchat": 3, "amateurtv": 2, "camsoda": 2}
POLL_DEFAULT_CONCURRENCY = 2
POLL_TIMEOUTS = {"chaturbate": 45.0}
POLL_DEFAULT_TIMEOUT = 20.0


async def _sleep_or_stop(stop_event: asyncio.Event, timeout: float) -> None:
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=max(0.05, timeout))
    except asyncio.TimeoutError:
        pass


def viewers_refresh_seconds(settings: dict | None) -> float:
    """Cada cuánto se actualiza viewer_counts.

    Independiente de check_interval_seconds: el sondeo sigue su ritmo y los conectores limitan
    la escritura de espectadores a este intervalo. 0 = en cada ciclo. Durante una grabación
    activa (que no pasa por el sondeo normal) el motor refresca los espectadores a este ritmo,
    o al de check_interval_seconds cuando es 0.
    """
    raw = (settings or {}).get("viewers_refresh_seconds", 30)
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return 30.0


async def _check_target(
    model: dict,
    connector,
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    stop_event: asyncio.Event,
    interval: float,
    platform_count: int = 0,
) -> None:
    """Comprueba un modelo y, si está en directo, arranca su grabación."""
    username = model["username"]
    platform_name = model["platform"]
    key = model_key(platform_name, username)
    if stop_event.is_set() or not session_mgr.recording_enabled or session_mgr.is_watch_paused():
        return
    store = models_store.get_store()
    quality = store.get_settings(key).get("recording_quality")
    timeout = POLL_TIMEOUTS.get(platform_name.lower(), POLL_DEFAULT_TIMEOUT)
    try:
        with quality_override(quality):
            stream_url = await asyncio.wait_for(
                connector.get_stream_url(username), timeout=timeout)
    except RateLimited as exc:
        now = time.time()
        cooldown = max(30.0, float(getattr(exc, "retry_after", 90.0) or 90.0))
        session_mgr.platform_cooldown[platform_name.lower()] = now + cooldown
        session_mgr.check_backoff[key] = now + cooldown
        print(i18n.tr("[aviso] {reason}. Se deja de comprobar {platform} durante {secs} s.",
                      reason=describe_error(exc), platform=platform_name,
                      secs=int(cooldown)))
        return
    except asyncio.CancelledError:
        raise
    except (TransientPlatformError, asyncio.TimeoutError, TimeoutError) as exc:
        now = time.time()
        warned = float(session_mgr.transient_warned.get(key, 0.0) or 0.0)
        if now - warned >= 120.0:
            session_mgr.transient_warned[key] = now
            print(i18n.tr("[aviso] No se pudo comprobar {username} ({platform}) ahora mismo: "
                          "{reason}; se reintentará pronto",
                          username=username, platform=platform_name,
                          reason=describe_error(exc)))
        session_mgr.check_backoff[key] = now + max(15.0, min(60.0, interval))
        return
    except Exception as exc:
        print(i18n.tr("[!] Error comprobando {username} ({platform}): {reason}",
                      username=username, platform=platform_name,
                      reason=describe_error(exc)))
        session_mgr.check_backoff[key] = time.time() + max(30.0, interval)
        return
    session_mgr.transient_warned.pop(key, None)

    if stop_event.is_set() or not session_mgr.recording_enabled or session_mgr.is_watch_paused():
        return
    allowed, _note = schedule_state(config_mgr.data["settings"], datetime.now().time())
    if not allowed:
        return
    if not session_mgr.state.in_focus(key):
        return

    if stream_url:
        session_mgr.check_backoff.pop(key, None)
        session_mgr.check_failures.pop(key, None)
    else:
        fails = session_mgr.check_failures.get(key, 0) + 1
        session_mgr.check_failures[key] = fails
        session_mgr.check_backoff[key] = time.time() + offline_backoff(
            interval, fails, platform=platform_name,
            model_count=platform_count, priority=store.get_priority(key))

    reason = getattr(connector, "unrecordable", {}).get(username.strip().lower())
    if reason:
        if session_mgr.unrecordable.get(key) != reason:
            print(i18n.tr("[i] {username} ({platform}): {reason}",
                          username=username, platform=platform_name, reason=i18n.tr(reason)))
        session_mgr.unrecordable[key] = reason
    else:
        session_mgr.unrecordable.pop(key, None)

    if not stream_url:
        return
    if not store.is_enabled(key):
        return
    if session_mgr.is_watch_paused():
        return
    if await session_mgr.is_recording(username, platform_name):
        return
    limit = int(float(config_mgr.data["settings"].get("max_concurrent_recordings", 0) or 0))
    if limit > 0 and not _make_room(session_mgr, key, limit, username):
        session_mgr.waiting_limit.add(key)
        session_mgr.check_backoff[key] = time.time() + max(1.0, interval)
        return
    session_mgr.waiting_limit.discard(key)

    if (
        config_mgr.data["settings"].get("notify_on_live", True)
        and store.wants_notify(key)
    ):
        session_mgr.notify(i18n.tr("En directo"),
                           i18n.tr("{username} ({platform_name}) está emitiendo. Grabando.",
                                   username=username, platform_name=platform_name),
                           f"model:{platform_name}::{username}")

    with quality_override(quality):
        await session_mgr.register_session(
            username=username,
            platform=platform_name,
            coro=record_worker(
                platform_connector=connector,
                model=model,
                stream_url=stream_url,
                config_mgr=config_mgr,
                session_mgr=session_mgr,
                stop_event=session_mgr.record_stop_event,
            ),
        )
    session_mgr.check_backoff[key] = time.time() + max(30.0, interval)


async def poll_loop(
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    connectors: dict,
    stop_event: asyncio.Event,
):
    """Vigila los canales sin bloquearse en recorridos largos.

    Cada plataforma tiene su propio cupo de comprobaciones simultáneas: Stripchat/AmateurTV
    van en paralelo y Chaturbate sigue su ritmo (una cada ~2,5 s), pero sin que las tareas
    de fondo de posts/perfiles le quiten turnos. Un modelo que termina de grabar se vuelve a
    comprobar al momento (por si solo cambió el enlace) y las sesiones recuperadas tras un
    reinicio pasan primero.
    """
    in_flight: dict[str, asyncio.Task] = {}
    in_platform: dict[str, str] = {}
    # clave -> próxima hora permitida para refrescar espectadores de una grabación activa
    viewer_refresh_at: dict[str, float] = {}
    last_summary = ""
    last_disk_check = 0.0

    async def reap_done() -> None:
        for key, task in list(in_flight.items()):
            if not task.done():
                continue
            in_flight.pop(key, None)
            in_platform.pop(key, None)
            try:
                task.result()
            except asyncio.CancelledError:
                pass
            except Exception as exc:  # _check_target ya registra lo suyo; red de seguridad
                print(i18n.tr("[!] Error en la comprobación de {key}: {exc}", key=key, exc=exc))

    try:
        while not stop_event.is_set():
            reload_changed = getattr(config_mgr, "reload_if_changed", None)
            if callable(reload_changed):
                await asyncio.to_thread(reload_changed, 1.0)
            else:
                await asyncio.to_thread(config_mgr.reload)
            settings = config_mgr.data["settings"]
            interval = float(settings.get("check_interval_seconds", 30))
            viewer_interval = viewers_refresh_seconds(settings)
            # Los conectores se crean al arrancar; propagar el ajuste para que un cambio en
            # Ajustes se aplique en la siguiente vuelta sin reiniciar el motor.
            for connector in (connectors or {}).values():
                csettings = getattr(connector, "settings", None)
                if isinstance(csettings, dict):
                    csettings["viewers_refresh_seconds"] = viewer_interval
            now = time.time()

            if session_mgr.recording_enabled and now - last_disk_check >= 30.0:
                last_disk_check = now
                min_free = float(config_mgr.data["settings"].get("min_free_gb", 20))

                def _low_disks() -> list[str]:
                    lows = []
                    for label, path in (
                        ("grabaciones", config_mgr.data["paths"]["output_dir"]),
                        ("temporales", config_mgr.data["paths"]["temp_dir"]),
                    ):
                        gb = free_gb(path)
                        if gb is not None and min_free > 0 and gb < min_free:
                            lows.append(f"{drive_label(path)} ({label}): {gb:.1f} GB libres")
                    return lows

                low = await asyncio.to_thread(_low_disks)
                if low:
                    session_mgr.stop_recording(remember=False)
                    session_mgr.disk_warning = (
                        f"Grabación pausada por poco espacio (mínimo {min_free:.0f} GB): "
                        + "; ".join(low)
                    )
                    session_mgr.notify(i18n.tr("Poco espacio en disco"),
                                       i18n.tr(session_mgr.disk_warning), "view:settings")

            if not session_mgr.recording_enabled:
                session_mgr.waiting_limit = set()
                if last_summary != "paused":
                    print(i18n.tr("[~] Vigilancia y grabación en pausa (pulsa Iniciar en el panel)."))
                    last_summary = "paused"
                await _sleep_or_stop(stop_event, 0.4)
                continue

            if session_mgr.is_watch_paused():
                paused_id = f"pause:{int(session_mgr.watch_paused_until or 0)}"
                if last_summary != paused_id:
                    minutes = max(1, int(round(session_mgr.watch_pause_remaining() / 60)))
                    print(i18n.tr("[~] Vigilancia pausada temporalmente ({minutes} min); las grabaciones en curso siguen.",
                                  minutes=minutes))
                    last_summary = paused_id
                await _sleep_or_stop(stop_event, 0.5)
                continue

            allowed, schedule_note = schedule_state(
                config_mgr.data["settings"], datetime.now().time())
            session_mgr.schedule_paused = None if allowed else schedule_note
            if not allowed:
                session_mgr.waiting_limit = set()
                if last_summary != "schedule":
                    print(i18n.tr("[~] Grabación en pausa: {note}.", note=i18n.tr(schedule_note)))
                    last_summary = "schedule"
                await _sleep_or_stop(stop_event, 0.4)
                continue

            await reap_done()
            models = load_targets()
            session_mgr.watching_count = len(models)
            active_keys = {
                key for key, task in session_mgr.active_sessions.items() if not task.done()
            }
            active_labels = [k.replace("::", " @ ") for k in active_keys]
            model_by_key = {
                model_key(m["platform"], m["username"]): m for m in models
            }
            active_viewer_cycle = max(
                0.05, viewer_interval if viewer_interval > 0 else interval
            )
            for stale_key in list(viewer_refresh_at):
                if stale_key not in active_keys:
                    viewer_refresh_at.pop(stale_key, None)
            for active_key in active_keys:
                viewer_refresh_at.setdefault(active_key, now + active_viewer_cycle)

            focus = session_mgr.state.focus_models
            if focus:
                head = i18n.tr("[~] Modo solo: {names}",
                               names=", ".join(sorted(k.split("::")[-1] for k in focus)))
            else:
                head = i18n.tr("[~] Vigilando {n} canal(es)", n=len(models))
            summary = i18n.tr(
                "{head} | Grabando ({n}): {names}",
                head=head,
                n=len(active_labels),
                names=", ".join(active_labels) if active_labels else i18n.tr("ninguno"),
            )
            if summary != last_summary:
                print(summary)
                last_summary = summary

            session_mgr.recently_ended = {
                k: t for k, t in session_mgr.recently_ended.items() if now - t < 300
            }
            limit = int(float(
                config_mgr.data["settings"].get("max_concurrent_recordings", 0) or 0))
            if limit > 0 and len(active_keys) < limit and session_mgr.waiting_limit:
                # Se liberó un hueco: los modelos en espera vuelven a ser candidatos ya.
                for waiting_key in list(session_mgr.waiting_limit):
                    session_mgr.check_backoff.pop(waiting_key, None)
                session_mgr.waiting_limit.clear()

            store = models_store.get_store()
            platform_counts = _platform_counts(models)
            candidates: dict[str, list] = {}
            for idx, model in enumerate(models):
                platform_name = model["platform"]
                platform_key = platform_name.lower()
                username = model["username"]
                key = model_key(platform_name, username)
                if key in active_keys or key in in_flight:
                    continue
                if not session_mgr.state.in_focus(key):
                    continue
                if connectors.get(platform_key) is None:
                    continue
                if session_mgr.check_backoff.get(key, 0.0) > now:
                    continue
                if session_mgr.platform_cooldown.get(platform_key, 0.0) > now:
                    continue
                clean_key = clean_model_key(key)
                recent = key in session_mgr.recently_ended or clean_key in session_mgr.recently_ended
                priority = store.get_priority(key)
                sort_key = (
                    0 if recent else 1,
                    -int(priority),
                    float(session_mgr.check_backoff.get(key, 0.0)),
                    idx,
                )
                candidates.setdefault(platform_key, []).append((sort_key, model, connectors[platform_key]))

            for platform_key, entries in candidates.items():
                if session_mgr.platform_cooldown.get(platform_key, 0.0) > time.time():
                    continue
                running = sum(1 for p in in_platform.values() if p == platform_key)
                slots = POLL_CONCURRENCY.get(platform_key, POLL_DEFAULT_CONCURRENCY) - running
                if slots <= 0:
                    continue
                entries.sort(key=lambda item: item[0])
                for _sort_key, model, connector in entries[:slots]:
                    key = model_key(model["platform"], model["username"])
                    if key in in_flight:
                        continue
                    task = asyncio.create_task(
                        _check_target(model, connector, config_mgr, session_mgr,
                                      stop_event, interval,
                                      platform_count=platform_counts.get(platform_key, 0)),
                        name=f"check:{key}",
                    )
                    in_flight[key] = task
                    in_platform[key] = platform_key

            # Las grabaciones activas no pasan por el sondeo normal: refrescar sus
            # espectadores con viewers_refresh_seconds (sin iniciar otra grabación; ver
            # el corte por is_recording en _check_target).
            for key in sorted(active_keys):
                if key in in_flight:
                    continue
                if time.time() < viewer_refresh_at.get(key, 0.0):
                    continue
                model = model_by_key.get(key)
                if model is None:
                    continue
                platform_key = model["platform"].lower()
                connector = connectors.get(platform_key)
                if connector is None:
                    viewer_refresh_at[key] = time.time() + active_viewer_cycle
                    continue
                cooldown = session_mgr.platform_cooldown.get(platform_key, 0.0)
                if cooldown > time.time():
                    viewer_refresh_at[key] = max(
                        viewer_refresh_at.get(key, 0.0), cooldown
                    )
                    continue
                running = sum(1 for p in in_platform.values() if p == platform_key)
                if running >= POLL_CONCURRENCY.get(platform_key, POLL_DEFAULT_CONCURRENCY):
                    continue
                task = asyncio.create_task(
                    _check_target(model, connector, config_mgr, session_mgr,
                                  stop_event, interval,
                                  platform_count=platform_counts.get(platform_key, 0)),
                    name=f"viewers:{key}",
                )
                in_flight[key] = task
                in_platform[key] = platform_key
                viewer_refresh_at[key] = time.time() + active_viewer_cycle

            if in_flight:
                await asyncio.wait(list(in_flight.values()), timeout=0.25,
                                   return_when=asyncio.FIRST_COMPLETED)
            else:
                sleep_for = 0.4
                if active_keys:
                    next_due = min(
                        (viewer_refresh_at.get(k, now) for k in active_keys),
                        default=now,
                    )
                    sleep_for = min(sleep_for, max(0.05, next_due - time.time()))
                await _sleep_or_stop(stop_event, sleep_for)
    finally:
        pending = [task for task in in_flight.values() if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)


def _make_room(session_mgr: SessionManager, key: str, limit: int, username: str) -> bool:
    """¿Puede empezar a grabarse `key` con el límite de grabaciones a la vez? Si no hay hueco
    pero hay una grabación de menos prioridad, se corta la más reciente de las de menor prioridad."""
    prio = models_store.get_store().get_priority
    active = [
        k for k, t in session_mgr.active_sessions.items()
        if not t.done() and k not in session_mgr.preempted_keys
    ]
    if len(active) < limit:
        return True
    mine = prio(key)
    lower = [k for k in active if prio(k) < mine]
    if not lower:
        return False
    victim = min(lower, key=lambda k: (prio(k), -session_mgr.session_started.get(k, 0.0)))
    session_mgr.preempted_keys.add(victim)
    session_mgr.active_sessions[victim].cancel()
    print(i18n.tr("[~] Límite de {limit} grabaciones: se corta {victim} para grabar a {username} (más prioridad).",
                  limit=limit, victim=victim.split("::")[-1], username=username))
    return True


async def main(start_recording: bool = False, port: int = 8085, host: str = "127.0.0.1"):
    log_buffer.install()
    # El idioma elegido en la app se guarda para que los avisos y registros sigan en su
    # idioma aunque el motor se reinicie (actualizaciones, «Reiniciar motor»...). En el
    # primer arranque se deduce del idioma del sistema.
    try:
        i18n.init_language()
    except Exception:
        pass
    config_mgr = ConfigManager("config.yaml")
    if config_mgr.data["settings"].get("low_priority", True):
        # El motor (y sus ffmpeg, que heredan la prioridad) va por debajo de lo normal:
        # grabando y uniendo no le quita fps a un juego abierto a la vez.
        applied = lower_process_priority()
        if applied:
            print(i18n.tr("[i] Prioridad del motor bajada ({applied}) para no quitar fps a otros programas",
                          applied=i18n.tr(applied)))
    nvenc_worker = NvencWorker(config_mgr.data)
    render_queue = asyncio.Queue()
    session_mgr = SessionManager(render_queue)
    session_mgr.load_render_history()
    post = PostProcessor(config_mgr)
    post.notifier = session_mgr.notify

    def on_merge_done(target: Path, pieces: list[Path], total: float) -> None:
        try:
            size_mb = target.stat().st_size / 1048576
        except OSError:
            size_mb = None

        def apply() -> None:
            session_mgr.record_merge(target, pieces, total, size_mb=size_mb)

        loop = RUNTIME.get("loop")
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(apply)
        else:
            apply()

    post.on_merged = on_merge_done
    on_launch = str(config_mgr.data["settings"].get("recording_on_launch", "off")).lower()
    if start_recording or on_launch == "on" or (on_launch == "last" and session_mgr.state.recording_was_on):
        session_mgr.start_recording()
    RUNTIME.update({
        "loop": asyncio.get_running_loop(),
        "session_mgr": session_mgr,
        "config_mgr": config_mgr,
        "nvenc_worker": nvenc_worker,
        "port": port,
    })
    if callable(RUNTIME.get("pending_notifier")):
        session_mgr.notifier = RUNTIME.pop("pending_notifier")
    stop_event = asyncio.Event()
    temp_root = Path(config_mgr.data["paths"]["temp_dir"])

    # La lista vive en models.db; la primera vez se migra desde urls.txt/config/app_state.json
    store = models_store.get_store()
    if store.migrate(parse_stream_url, Path("urls.txt"), Path("app_state.json"),
                     config_mgr.get_models(enabled_only=False)):
        print(i18n.tr("[i] Lista de modelos migrada a la base de datos (el urls.txt original queda en urls.txt.bak)"))

    # Varios puestos de render; cuántos trabajan lo decide el ajuste "renders a la vez" (en vivo)
    consumer_task = asyncio.gather(*(
        nvenc_consumer_supervised(nvenc_worker, render_queue, stop_event, session_mgr=session_mgr, post=post,
                                  config_mgr=config_mgr, slot=i)
        for i in range(MAX_RENDER_SLOTS)
    ))
    reporter_task = asyncio.create_task(
        status_reporter(temp_root, render_queue, session_mgr, stop_event, interval=30.0)
    )
    watchdog_task = asyncio.create_task(stall_watchdog(session_mgr, config_mgr, stop_event))
    recovery_task = asyncio.create_task(
        orphan_recovery_loop(config_mgr, session_mgr, render_queue, stop_event, interval_sec=45.0, post=post)
    )

    web_runner = await start_web_server(
        config_mgr=config_mgr,
        session_mgr=session_mgr,
        render_queue=render_queue,
        host=host,
        port=port,
        post=post,
    )

    async with aiohttp.ClientSession(proxy=proxy_url(config_mgr.data["settings"]) or None) as http_session:
        settings = {**config_mgr.data["settings"],
                    "ffmpeg_path": config_mgr.data["paths"].get("ffmpeg_path", "ffmpeg")}
        amateur_tv = AmateurTVPlatform(http_session, settings)
        connectors = {
            "chaturbate": ChaturbatePlatform(http_session, settings),
            "stripchat": StripchatPlatform(http_session, settings),
            "amateurtv": amateur_tv,
            "es.amateur": amateur_tv,
            "camsoda": CamSodaPlatform(http_session, settings),
        }
        RUNTIME["connectors"] = connectors  # la API los usa para leer perfiles públicos

        async def record_from_url(raw_url: str, wait: bool = False) -> dict:
            """Graba una URL pegada a mano: sala de una plataforma o lista HLS directa."""
            from record_url import parse_stream_url
            raw_url = str(raw_url or "").strip()
            if not raw_url.startswith(("http://", "https://")):
                raw_url = f"https://{raw_url}"
            if not await safe_remote_url(raw_url):
                return {"ok": False, "msg": i18n.tr("Destino no permitido")}
            media_path = raw_url.split("?")[0].lower()
            if media_path.endswith((".m3u8", ".mp4", ".ts")):
                # Enlace directo a la emisión: ffmpeg la captura (con el conector de AmateurTV,
                # que sabe partir la salida en trozos y admite cualquier lista HLS).
                host = urlparse(raw_url).hostname or "url"
                platform_name = "URL"
                username = re.sub(r"[^\w.-]+", "_", host)[:40] or "url"
                connector = amateur_tv
            else:
                parsed = parse_stream_url(raw_url)
                if not parsed:
                    return {"ok": False, "msg": i18n.tr("No se pudo interpretar la URL.")}
                platform_name, username = parsed
                connector = connectors.get(platform_name.lower())
                if connector is None:
                    return {"ok": False, "msg": i18n.tr("Plataforma no soportada: {platform_name}.",
                                                       platform_name=platform_name)}
            if await session_mgr.is_recording(username, platform_name):
                return {"ok": False, "msg": i18n.tr("{username} ya se está grabando.", username=username)}

            async def capture() -> None:
                model = {"username": username, "platform": platform_name}
                while not stop_event.is_set():
                    if platform_name == "URL":
                        stream_url = raw_url
                    else:
                        stream_url = await connector.get_stream_url(username)
                    if stream_url:
                        await record_worker(connector, model, stream_url, config_mgr,
                                            session_mgr, stop_event)
                        return
                    if not wait:
                        print(i18n.tr("[i] {username} ({platform}) no está emitiendo en público ahora mismo.",
                                      username=username, platform=platform_name))
                        return
                    await asyncio.sleep(float(config_mgr.data["settings"].get("check_interval_seconds", 30)))

            if not await session_mgr.register_session(username, platform_name, capture()):
                return {"ok": False, "msg": i18n.tr("Esa sesión ya está abierta.")}
            return {"ok": True, "msg": (i18n.tr("Esperando a que {username} esté en directo...", username=username)
                                        if wait else i18n.tr("Grabando {username} ({platform_name})...",
                                                            username=username, platform_name=platform_name))}

        RUNTIME["record_url"] = record_from_url

        def webhook_listener(title: str, message: str, target: str | None = None) -> None:
            """Manda cada aviso al webhook configurado, sin bloquear la grabación."""
            st = config_mgr.data["settings"]
            url = str(st.get("webhook_url") or "").strip()
            if not url:
                return
            task = asyncio.create_task(webhooks.send(
                http_session, url, str(st.get("webhook_template") or ""), title, message, target
            ))
            RUNTIME.setdefault("webhook_tasks", set()).add(task)
            task.add_done_callback(RUNTIME["webhook_tasks"].discard)

        session_mgr.notify_listeners.append(webhook_listener)

        avatar_task = asyncio.create_task(avatar_loop(connectors, stop_event))
        media_task = asyncio.create_task(media_loop(connectors, stop_event))
        posts_task = asyncio.create_task(
            posts.posts_loop(config_mgr, connectors, session_mgr, stop_event))
        telegram_task = asyncio.create_task(
            telegram_loop(config_mgr, session_mgr, http_session, stop_event))

        print(i18n.tr("=== StreamRecorder iniciado (Ctrl+C para detener) ==="))
        shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        web_url = f"http://{shown}:{port}" + (
            i18n.tr(" (escucha en toda la red)") if shown != host else "")
        print(i18n.tr("[i] Panel web: {url}", url=web_url))
        print(i18n.tr("[i] Lista de modelos: {path}", path=store.path.resolve()))

        try:
            await poll_loop(config_mgr, session_mgr, connectors, stop_event)
        except asyncio.CancelledError:
            pass
        finally:
            stop_event.set()
            session_mgr.stop_recording(remember=False)
            reporter_task.cancel()
            recovery_task.cancel()
            watchdog_task.cancel()
            avatar_task.cancel()
            media_task.cancel()
            posts_task.cancel()
            telegram_task.cancel()
            await asyncio.gather(reporter_task, recovery_task, watchdog_task, avatar_task,
                                 media_task, posts_task, telegram_task, return_exceptions=True)
            await session_mgr.wait_all_sessions()
            if RUNTIME.get("fast_exit"):
                # Cierre de la app: no esperar a la cola de render; lo pendiente se rehace al abrir
                nvenc_worker.kill_all()
                post.kill_all()
                consumer_task.cancel()
                await asyncio.gather(consumer_task, return_exceptions=True)
            else:
                await render_queue.join()
                await consumer_task
            await web_runner.cleanup()


if __name__ == "__main__":
    try:
        # Como script se mantiene el comportamiento clásico: vigila y graba desde el arranque
        asyncio.run(main(start_recording=True))
    except KeyboardInterrupt:
        print(i18n.tr("\n[i] Deteniendo StreamRecorder..."))
