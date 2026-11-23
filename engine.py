"""Motor de StreamRecorder sin ventana (lo arranca la app de escritorio Tauri).

Uso:  StreamRecorderEngine.exe --data-dir <carpeta con config.yaml/urls.txt> [--port 8085]
"""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import sys
import time
import traceback


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Motor de StreamRecorder")
    p.add_argument("--data-dir", required=True, help="Carpeta con config.yaml, urls.txt, app_state.json")
    p.add_argument("--port", type=int, default=8085)
    p.add_argument("--start-recording", action="store_true")
    return p.parse_args()


def run() -> int:
    args = parse_args()
    data_dir = Path(args.data_dir).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(data_dir)  # main.py usa rutas relativas (config.yaml, urls.txt...)

    # Sin consola: todo al log
    logs = data_dir / "logs"
    logs.mkdir(exist_ok=True)
    if sys.stdout is None or sys.stderr is None or getattr(sys, "frozen", False):
        log = open(logs / "engine.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = log
        sys.stderr = log

    from core.winproc import hide_child_console_windows
    hide_child_console_windows()

    import main as core_main

    print(f"\n=== Motor iniciado {time.strftime('%Y-%m-%d %H:%M:%S')} · datos: {data_dir} · puerto {args.port} ===")

    async def runner() -> None:
        task = asyncio.create_task(core_main.main(start_recording=args.start_recording, port=args.port))
        core_main.RUNTIME["request_shutdown"] = task.cancel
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
    print("=== Motor detenido ===")
    return 0


if __name__ == "__main__":
    sys.exit(run())
