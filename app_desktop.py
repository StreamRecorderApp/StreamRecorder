"""Lanzador de escritorio: ejecuta la lógica original de main.py y muestra el panel en una ventana."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import socket
import sys
import threading
import time
import traceback
import webbrowser

HOST = "127.0.0.1"
PORT = 8085  # Puerto que usa main.start_web_server


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = get_base_dir()
# main.py usa rutas relativas (config.yaml, urls.txt)
os.chdir(BASE_DIR)

# En el .exe sin consola, stdout/stderr son None: mandamos todo a un log
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
if sys.stdout is None or sys.stderr is None or getattr(sys, "frozen", False):
    _log = open(LOG_DIR / "streamrecorder.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = _log
    sys.stderr = _log

def _hide_child_console_windows() -> None:
    """La app no tiene consola: sin esto, cada ffmpeg/ffprobe abre su propia ventana de terminal."""
    if sys.platform != "win32":
        return
    import subprocess

    no_window = subprocess.CREATE_NO_WINDOW
    original_init = subprocess.Popen.__init__

    def patched_init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | no_window
        original_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = patched_init  # también lo usa asyncio.create_subprocess_exec


_hide_child_console_windows()

import main as core_main  # noqa: E402


def wait_for_port(host: str, port: int, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def port_in_use(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def ask_running_instance_to_show() -> None:
    import urllib.request

    try:
        req = urllib.request.Request(f"http://{HOST}:{PORT}/app/show", data=b"", method="POST")
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        pass


def _asset(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def make_tray_image():
    from PIL import Image, ImageDraw

    try:
        return Image.open(_asset("app.png")).convert("RGBA").resize((64, 64), Image.LANCZOS)
    except Exception:
        pass  # sin el icono, se dibuja uno sencillo

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 12, 60, 52), radius=10, fill=(32, 38, 50, 255), outline=(90, 100, 120, 255), width=3)
    d.ellipse((22, 22, 42, 42), fill=(229, 62, 62, 255))
    return img


def run() -> None:
    start_minimized = "--minimized" in sys.argv

    # Una sola instancia: si ya hay una abierta (quizá en la bandeja), la mostramos y salimos
    if port_in_use(HOST, PORT):
        ask_running_instance_to_show()
        return

    loop = asyncio.new_event_loop()
    holder: dict = {"quitting": False}

    def backend() -> None:
        asyncio.set_event_loop(loop)
        task = loop.create_task(core_main.main())
        holder["task"] = task
        try:
            loop.run_until_complete(task)
        except BaseException:
            traceback.print_exc()

    print(f"\n=== Inicio app escritorio {time.strftime('%Y-%m-%d %H:%M:%S')} ===")
    thread = threading.Thread(target=backend, name="StreamRecorderBackend", daemon=True)
    thread.start()

    url = f"http://{HOST}:{PORT}"
    if not wait_for_port(HOST, PORT):
        print("[!] El panel no respondió a tiempo (¿puerto 8085 ocupado por otra instancia?)")

    def session_mgr():
        return core_main.RUNTIME.get("session_mgr")

    def call_in_backend(fn) -> None:
        lp = core_main.RUNTIME.get("loop")
        if lp is not None:
            lp.call_soon_threadsafe(fn)

    try:
        import webview
    except ImportError:
        webview = None

    if webview is None:
        webbrowser.open(url)
        try:
            while thread.is_alive():
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
        _shutdown(holder, loop, thread)
        return

    window = webview.create_window(
        "StreamRecorder", url=url, width=1400, height=900, min_size=(900, 600), hidden=start_minimized
    )

    # ---------- bandeja del sistema ----------
    tray = None
    try:
        import pystray

        def show_window(*_):
            window.show()
            window.restore()

        def toggle_recording(*_):
            sm = session_mgr()
            if sm is None:
                return
            call_in_backend(sm.stop_recording if sm.recording_enabled else sm.start_recording)

        def recording_label(_item) -> str:
            sm = session_mgr()
            return "Detener vigilancia y grabación" if sm and sm.recording_enabled else "Iniciar vigilancia y grabación"

        def quit_app(*_):
            holder["quitting"] = True
            if tray is not None:
                tray.stop()
            window.destroy()

        tray = pystray.Icon(
            "StreamRecorder",
            make_tray_image(),
            "StreamRecorder",
            menu=pystray.Menu(
                pystray.MenuItem("Abrir panel", show_window, default=True),
                pystray.MenuItem(recording_label, toggle_recording),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Salir (detiene grabaciones)", quit_app),
            ),
        )
        tray.run_detached()

        core_main.RUNTIME["show_window"] = show_window

        def notifier(title: str, message: str) -> None:
            tray.notify(message, title)

        sm = session_mgr()
        if sm is not None:
            sm.notifier = notifier
        else:
            core_main.RUNTIME["pending_notifier"] = notifier
    except Exception as exc:
        print(f"[!] Bandeja del sistema no disponible: {exc}")

    def on_closing():
        cfg = core_main.RUNTIME.get("config_mgr")
        close_to_tray = bool(cfg and cfg.data["settings"].get("close_to_tray", True))
        if tray is not None and close_to_tray and not holder["quitting"]:
            window.hide()
            if not holder.get("tray_hint_shown"):
                holder["tray_hint_shown"] = True
                try:
                    tray.notify("Sigue funcionando en la bandeja. Para salir: clic derecho en el icono > Salir.", "StreamRecorder")
                except Exception:
                    pass
            return False  # cancela el cierre
        return True

    window.events.closing += on_closing

    try:
        webview.start()
    finally:
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass
        _shutdown(holder, loop, thread)


def _shutdown(holder: dict, loop, thread) -> None:
    """Al salir: detener vigilancia y dejar que las grabaciones cierren.
    Lo que quede sin renderizar se recupera solo en el próximo arranque."""
    task = holder.get("task")
    if task is not None and not task.done():
        print("[i] Cerrando: deteniendo grabaciones...")
        loop.call_soon_threadsafe(task.cancel)
        thread.join(timeout=20.0)


if __name__ == "__main__":
    run()
