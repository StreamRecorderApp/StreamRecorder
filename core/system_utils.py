"""Utilidades de sistema: espacio en disco y arranque con Windows."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys

AUTOSTART_NAME = "StreamRecorderStudio"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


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
