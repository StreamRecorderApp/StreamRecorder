"""Procesos hijo sin ventana en Windows.

La app no tiene consola: sin esto, cada ffmpeg/ffprobe abre su propia ventana de terminal.
"""
import subprocess
import sys

_patched = False


def hide_child_console_windows() -> None:
    global _patched
    if sys.platform != "win32" or _patched:
        return
    _patched = True
    no_window = subprocess.CREATE_NO_WINDOW
    original_init = subprocess.Popen.__init__

    def patched_init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | no_window
        original_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = patched_init  # también lo usa asyncio.create_subprocess_exec
