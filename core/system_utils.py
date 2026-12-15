"""Utilidades de sistema: espacio en disco, prioridad del proceso y arranque con Windows."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys

AUTOSTART_NAME = "StreamRecorderStudio"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# Clases de prioridad de Windows
_BELOW_NORMAL = 0x4000


def lower_process_priority() -> str | None:
    """Baja la prioridad del motor (y de los ffmpeg que lanza) para no quitar fps a un juego.

    En Windows los procesos hijos heredan la clase de prioridad del padre, así que basta con
    hacerlo aquí una vez al arrancar. Devuelve una descripción de lo aplicado o None.
    """
    try:
        if os.name == "nt":
            import ctypes
            kernel = ctypes.windll.kernel32
            # El pseudo-handle del proceso es (HANDLE)-1: sin los tipos correctos se trunca
            # a 32 bits y SetPriorityClass falla.
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            kernel.SetPriorityClass.restype = ctypes.c_bool
            if kernel.SetPriorityClass(kernel.GetCurrentProcess(), _BELOW_NORMAL):
                return "por debajo de lo normal"
            return None
        os.nice(10)  # Linux / macOS
        return "nice 10"
    except Exception:
        return None


def free_gb(path: Path | str) -> float | None:
    """GB libres en la unidad de `path` (aunque la carpeta aún no exista)."""
    p = Path(path)
    probe = p
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free / (1024 ** 3)
    except OSError:
        return None


def drive_label(path: Path | str) -> str:
    return Path(path).anchor.rstrip("\\/") or str(path)


def autostart_supported() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def autostart_command() -> str:
    return f'"{Path(sys.executable).resolve()}" --minimized'


def is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, AUTOSTART_NAME)
            return bool(value)
    except OSError:
        return False


def set_autostart(enabled: bool) -> bool:
    """Activa/desactiva el arranque con Windows (solo con el .exe). Devuelve el estado final."""
    if not autostart_supported():
        return False
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, AUTOSTART_NAME)
            except FileNotFoundError:
                pass
    return is_autostart_enabled()
