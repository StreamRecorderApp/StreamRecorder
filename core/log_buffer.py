"""Guarda en memoria las últimas líneas de salida (print) para mostrarlas en la pestaña Registro."""
from __future__ import annotations

from collections import deque
import logging
import sys
import threading
import time

ERROR_MARKERS = ("[!]", "[X]", "Traceback", "Error", "error:", "Exception")
WARN_MARKERS = ("[aviso]", "[-]", "atascada", "Poco espacio")

_lines: deque[tuple[str, str, str]] = deque(maxlen=800)  # (hora, nivel, texto)
_lock = threading.Lock()
_installed = False


def classify(text: str) -> str:
    if any(m in text for m in ERROR_MARKERS):
        return "error"
    if any(m in text for m in WARN_MARKERS):
        return "warn"
    return "info"


class _Tee:
    def __init__(self, inner):
        self._inner = inner
        self._partial = ""

    def write(self, data: str) -> int:
        if self._inner is not None:
            try:
                self._inner.write(data)
            except Exception:
                pass
        with _lock:
            self._partial += data
            *complete, self._partial = self._partial.split("\n")
            stamp = time.strftime("%H:%M:%S")
            for line in complete:
                if line.strip():
                    _lines.append((stamp, classify(line), line.rstrip()))
        return len(data)

    def flush(self) -> None:
        if self._inner is not None:
            try:
                self._inner.flush()
            except Exception:
                pass

    def __getattr__(self, name):
        return getattr(self._inner, name)


def install() -> None:
    """Duplica stdout/stderr hacia el búfer (sin dejar de escribir en consola o log)."""
    global _installed
    if _installed:
        return
    _installed = True
    sys.stdout = _Tee(sys.stdout)
    sys.stderr = _Tee(sys.stderr)
    # Errores internos de aiohttp/asyncio (antes se perdían) también al registro
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="[!] %(name)s: %(message)s")


def recent(limit: int = 400) -> list[tuple[str, str, str]]:
    with _lock:
        return list(_lines)[-limit:]


def error_count(since_lines: int = 400) -> int:
    with _lock:
        return sum(1 for _, lvl, _ in list(_lines)[-since_lines:] if lvl == "error")
