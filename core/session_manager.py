import asyncio
import json
import os
from pathlib import Path
import sys
import time

from core import i18n
from core.app_state import AppState

HISTORY_FILE = Path(".render_history.json")


class SessionManager:
    def __init__(self, render_queue: asyncio.Queue):
        self.render_queue = render_queue
        self.active_sessions: dict[str, asyncio.Task] = {}
        self._lock = asyncio.Lock()
        # Control de vigilancia/grabación (el render funciona siempre)
        self.recording_enabled = False
        self.watch_paused_until: float | None = None  # pausa temporal de la vigilancia (epoch)
        self.record_stop_event = asyncio.Event()
        self.wake_event = asyncio.Event()
        self.state = AppState("app_state.json")
        self.render_progress: dict[str, dict] = {}   # sesión -> info del render en curso
        self.notifier = None                          # callable(title, message) que pone la app de escritorio
        self.notify_listeners: list = []              # otros oyentes (p. ej. eventos de la API)
        self.disk_warning: str | None = None
        # clave -> (dirección de la emisión, cabeceras) mientras se graba: para verla en directo
        self.live_urls: dict[str, tuple] = {}  # clave -> (url, cabeceras, conector)
        self.session_dirs: dict[str, Path] = {}       # clave -> carpeta temporal de la grabación en curso
        self.session_started: dict[str, float] = {}   # clave -> inicio de la grabación
        self.stalled_keys: set[str] = set()           # grabaciones cortadas por el vigilante
        self.recently_ended: dict[str, float] = {}    # clave -> fin de su última grabación (para reabrirla cuanto antes)
        self.unrecordable: dict[str, str] = {}        # clave -> motivo (en directo pero no grabable)
        self.check_backoff: dict[str, float] = {}     # clave -> no comprobar antes de esta hora
        self.check_failures: dict[str, int] = {}      # comprobaciones seguidas sin directo
        self.master_failures: dict[str, int] = {}     # clave -> 404/410 seguidos de la lista maestra
        self.transient_warned: dict[str, float] = {}   # modelo -> última vez que se avisó de un fallo pasajero
        self.platform_cooldown: dict[str, float] = {}  # plataforma -> no consultar antes de esta hora
        self.waiting_limit: set[str] = set()          # en directo pero sin hueco (límite de grabaciones)
        self.schedule_paused: str | None = None       # motivo si el horario de grabación está en pausa
        self.watching_count = 0                       # canales vigilados en la última pasada
        self.preempted_keys: set[str] = set()         # cortadas para dejar sitio a una de más prioridad
        self.paused_keys: set[str] = set()            # cortadas a mano al pausar la modelo
        from collections import deque
        self.render_history = deque(maxlen=25)        # renders terminados (para el panel)

    def load_render_history(self, path: Path = HISTORY_FILE) -> None:
        """Recupera los renders terminados de la última vez (el panel no empieza vacío)."""
        try:
            items = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(items, list):
            return
        seen = set()
        unique = []
        for item in items:
            if not isinstance(item, dict):
                continue
            key = (item.get("name"), bool(item.get("ok")))
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        maxlen = self.render_history.maxlen or 25
        self.render_history.clear()
        self.render_history.extend(unique[:maxlen])

    def add_render_entry(self, entry: dict) -> None:
        """Añade una fila al historial sin repetir sesión y resultado (reemplaza la anterior)."""
        name = entry.get("name")
        ok = bool(entry.get("ok"))
        if name is None:
            self.render_history.appendleft(entry)
            return
        kept = [
            item for item in self.render_history
            if not (isinstance(item, dict) and item.get("name") == name
                    and bool(item.get("ok")) == ok)
        ]
        maxlen = self.render_history.maxlen or 25
        self.render_history.clear()
        self.render_history.append(entry)
        self.render_history.extend(kept[: maxlen - 1])

    def save_render_history(self, path: Path = HISTORY_FILE) -> None:
        """Guarda el historial para el siguiente arranque (best effort: nunca corta un render)."""
        p = Path(path)
        tmp = p.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(list(self.render_history), ensure_ascii=False), encoding="utf-8")
            tmp.replace(p)
        except (OSError, TypeError, ValueError):
            pass

    def record_merge(self, target: Path, pieces: list[Path], total_secs: float,
                     size_mb: float | None = None, path: Path = HISTORY_FILE) -> None:
        """Actualiza «Terminados recientemente» cuando varios trozos acaban en un solo vídeo.

        Deja una sola fila (la del vídeo final) con la duración total y `parts`, y quita las
        filas de los trozos que ya están dentro de ella.
        """
        target_key = os.path.normcase(str(target))
        removed = {os.path.normcase(str(p)) for p in pieces if os.path.normcase(str(p)) != target_key}
        updated = None
        kept: list[dict] = []
        for item in self.render_history:
            p = item.get("path")
            key = os.path.normcase(str(p)) if p else None
            if key == target_key:
                updated = dict(item)
            elif key in removed:
                continue
            else:
                kept.append(item)
        if updated is None:
            updated = {
                "name": target.stem, "ok": True, "video_secs": None, "render_secs": 0.0,
                "finished": time.strftime("%H:%M"), "codec": "h264", "size_mb": None,
                "path": str(target),
            }
        updated["video_secs"] = float(total_secs)
        updated["parts"] = len(pieces)
        updated["finished"] = time.strftime("%H:%M")
        if size_mb is not None:
            updated["size_mb"] = float(size_mb)
        self.render_history.clear()
        self.render_history.append(updated)
        maxlen = self.render_history.maxlen or 25
        self.render_history.extend(kept[: maxlen - 1])
        self.save_render_history(path)

    def notify(self, title: str, message: str, target: str | None = None) -> None:
        """Aviso al sistema y a la app. `target` dice qué abrir al pulsarlo:
        'model:Plataforma::usuario' o 'view:live|library|render|settings'."""
        print(i18n.tr("[i] {title}: {message}", title=title, message=message))
        if callable(self.notifier):
            try:
                self.notifier(title, message)
            except Exception as exc:
                print(i18n.tr("[!] No se pudo mostrar el aviso: {exc}", exc=exc))
        for fn in self.notify_listeners:
            if callable(fn):
                try:
                    fn(title, message, target)
                except Exception as exc:
                    print(i18n.tr("[!] No se pudo mostrar el aviso: {exc}", exc=exc))

    def mark_rendering(self, session_dir, name: str) -> None:
        self.render_progress[name] = {
            "session_dir": str(session_dir),
            "status": "Renderizando",
            "started_at": time.time(),
        }

    def unmark_rendering(self, name: str) -> None:
        self.render_progress.pop(name, None)

    def start_recording(self) -> None:
        if self.recording_enabled:
            return
        self.recording_enabled = True
        self.watch_paused_until = None
        self.disk_warning = None
        self.state.set_recording_was_on(True)
        self.record_stop_event = asyncio.Event()  # evento nuevo para las grabaciones de esta tanda
        self.wake_event.set()

    def stop_recording(self, remember: bool = True) -> None:
        """Pausa la vigilancia y corta las grabaciones activas (se encolan para render)."""
        self.recording_enabled = False
        self.watch_paused_until = None
        if remember:
            self.state.set_recording_was_on(False)
        self.unrecordable.clear()
        self.waiting_limit.clear()
        self.check_backoff.clear()
        self.check_failures.clear()
        self._clear_runtime_connectors()
        self.record_stop_event.set()
        self.wake_event.set()

    @staticmethod
    def _clear_runtime_connectors() -> None:
        """Limpia los motivos y espectadores cacheados por los conectores del runtime."""
        main_mod = sys.modules.get("main")
        runtime = getattr(main_mod, "RUNTIME", None) if main_mod is not None else None
        connectors = runtime.get("connectors") if isinstance(runtime, dict) else None
        if not isinstance(connectors, dict):
            return
        for connector in connectors.values():
            for attr in ("unrecordable", "viewer_counts"):
                data = getattr(connector, attr, None)
                if isinstance(data, dict):
                    data.clear()

    def pause_watching(self, seconds: float) -> float:
        """Deja de comprobar canales (sin cortar las grabaciones en curso) durante `seconds`."""
        until = time.time() + max(1.0, float(seconds))
        self.watch_paused_until = until
        self.wake_event.set()
        return until

    def resume_watching(self) -> None:
        self.watch_paused_until = None
        self.wake_event.set()

    def is_watch_paused(self) -> bool:
        until = self.watch_paused_until
        if until is None:
            return False
        if time.time() >= until:
            self.watch_paused_until = None
            return False
        return True

    def watch_pause_remaining(self) -> float:
        until = self.watch_paused_until
        if until is None:
            return 0.0
        return max(0.0, until - time.time())

    def active_count(self) -> int:
        return sum(1 for t in self.active_sessions.values() if not t.done())

    @staticmethod
    def make_key(username: str, platform: str) -> str:
        return f"{platform.lower()}::{username.lower()}"

    async def stop_session(self, username: str, platform: str, reason: str = "paused") -> bool:
        """Corta la grabación en curso de una modelo.

        Lo grabado se encola para render igual que cuando se apaga la vigilancia entera.
        Devuelve True si había una grabación activa.
        """
        key = self.make_key(username, platform)
        async with self._lock:
            task = self.active_sessions.get(key)
        if task is None or task.done():
            return False
        if reason == "paused":
            self.paused_keys.add(key)
        task.cancel()
        return True

    async def is_recording(self, username: str, platform: str) -> bool:
        key = self.make_key(username, platform)
        async with self._lock:
            task = self.active_sessions.get(key)
            return task is not None and not task.done()

    async def register_session(self, username: str, platform: str, coro) -> bool:
        key = self.make_key(username, platform)
        async with self._lock:
            existing = self.active_sessions.get(key)
            if existing is not None and not existing.done():
                if hasattr(coro, "close"):
                    coro.close()
                return False

            task = asyncio.create_task(coro, name=key)
            self.active_sessions[key] = task

            def _cleanup(_t: asyncio.Task, k: str = key):
                if self.active_sessions.get(k) is _t:
                    self.active_sessions.pop(k, None)

            task.add_done_callback(_cleanup)
            return True

    async def enqueue_render(self, session_dir: Path, formatted_name: str) -> None:
        await self.render_queue.put((session_dir, formatted_name))

    async def wait_all_sessions(self) -> None:
        async with self._lock:
            tasks = [t for t in self.active_sessions.values() if not t.done()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
