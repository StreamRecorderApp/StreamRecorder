"""Motor de StreamRecorder sin ventana (lo arranca la app de escritorio Tauri).

Uso:  StreamRecorderEngine.exe --data-dir <carpeta con config.yaml/urls.txt> [--port 8085]
"""
from __future__ import annotations

import argparse
import asyncio
import os
import signal

# El envío rápido de archivos de Windows (TransmitFile) no admite más de 2 GB por llamada: los vídeos
# grandes llegaban vacíos al reproductor. aiohttp lo lee al importarse, así que va antes de todo.
os.environ.setdefault("AIOHTTP_NOSENDFILE", "1")
from pathlib import Path
import sys
import time
import traceback


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Motor de StreamRecorder")
    p.add_argument("--data-dir", required=True, help="Carpeta con config.yaml, urls.txt, app_state.json")
    p.add_argument("--port", type=int, default=8085)
    p.add_argument("--host", default="127.0.0.1",
                   help="Dirección donde escucha el panel web (0.0.0.0 para toda la red)")
    p.add_argument("--start-recording", action="store_true")
    return p.parse_args()


def start_lag_watchdog(limit: float = 3.0) -> None:
    """Si el bucle de eventos se bloquea más de `limit` s, anota en el log dónde está atascado
    (una vez por bloqueo). Sirve para encontrar trabajo pesado que se hace sin pasar a otro hilo."""
    import threading

    loop = asyncio.get_running_loop()
    main_ident = threading.get_ident()
    beat = [time.monotonic()]

    def tick() -> None:
        beat[0] = time.monotonic()
        loop.call_later(0.5, tick)

    loop.call_soon(tick)

    def watch() -> None:
        reported = False
        while True:
            time.sleep(1.0)
            lag = time.monotonic() - beat[0]
            if lag > limit and not reported:
                reported = True
                frame = sys._current_frames().get(main_ident)
                where = "".join(traceback.format_stack(frame)[-6:]) if frame else "?"
                from core import i18n
                print(i18n.tr("[lag] Motor bloqueado {lag} s en:\n{where}",
                              lag=f"{lag:.1f}", where=where))
            elif lag <= limit:
                reported = False

    threading.Thread(target=watch, name="lag-watchdog", daemon=True).start()


def run() -> int:
    args = parse_args()
    data_dir = Path(args.data_dir).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(data_dir)  # main.py usa rutas relativas (config.yaml, urls.txt...)

    # Sin consola: todo al log. Con búfer grande (y un volcado periódico) para que una
    # escritura lenta en disco no bloquee el bucle de asyncio y abra huecos al grabar.
    logs = data_dir / "logs"
    logs.mkdir(exist_ok=True)
    if sys.stdout is None or sys.stderr is None or getattr(sys, "frozen", False):
        log = open(logs / "engine.log", "a", encoding="utf-8", buffering=64 * 1024)
        sys.stdout = log
        sys.stderr = log
        import threading

        def _flush_log() -> None:
            while True:
                time.sleep(1.0)
                try:
                    log.flush()
                except (OSError, ValueError):
                    return

        threading.Thread(target=_flush_log, name="log-flush", daemon=True).start()

    from core.winproc import hide_child_console_windows
    hide_child_console_windows()

    import main as core_main

    from core import i18n
    # Idioma antes de cualquier línea de inicio (guardado por la app o, si no, del sistema)
    i18n.init_language()
    print(i18n.tr("\n=== Motor iniciado {time} · datos: {data} · puerto {port} ===",
                  time=time.strftime('%Y-%m-%d %H:%M:%S'), data=data_dir, port=args.port))

    async def runner() -> None:
        start_lag_watchdog()
        task = asyncio.create_task(
            core_main.main(start_recording=args.start_recording, port=args.port, host=args.host)
        )
        core_main.RUNTIME["request_shutdown"] = task.cancel
        # Docker y systemd paran con SIGTERM: se cierra igual que con Ctrl+C (grabaciones
        # finalizadas y cola de render terminada) en vez de morir de golpe.
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, task.cancel)
            except NotImplementedError:
                break  # Windows no soporta add_signal_handler; ahí manda el apagado de la app
        try:
            await task
        except asyncio.CancelledError:
            pass

    try:
        asyncio.run(runner())
    except KeyboardInterrupt:
        pass
    except BaseException:
        traceback.print_exc()
        return 1
    from core import i18n
    print(i18n.tr("=== Motor detenido ==="))
    return 0


if __name__ == "__main__":
    sys.exit(run())
