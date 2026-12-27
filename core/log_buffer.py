"""Guarda en memoria las últimas líneas de salida (print) para mostrarlas en la pestaña Registro."""
from __future__ import annotations

from collections import deque
import logging
import sys
import threading
import time

ERROR_MARKERS = ("[!]", "[X]", "Traceback", "Error", "error:", "Exception")
WARN_MARKERS = ("[aviso]", "[warn]", "[-]", "atascada", "stalled", "Poco espacio", "Low disk")

MAX_LINES = 10000

_lines: deque[tuple[str, str, str]] = deque(maxlen=MAX_LINES)  # (hora, nivel, texto)
_lock = threading.Lock()
_installed = False
# Totales de la sesión: el contador de errores no baja cuando las líneas viejas
# salen de la ventana (antes el aviso de la barra lateral parecía decrecer).
_error_total = 0
_warn_total = 0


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
                    level = classify(line)
                    _lines.append((stamp, level, line.rstrip()))
                    global _error_total, _warn_total
                    if level == "error":
                        _error_total += 1
                    elif level == "warn":
                        _warn_total += 1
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
    logging.getLogger("asyncio").addFilter(_AsyncioNoiseFilter())


class _AsyncioNoiseFilter(logging.Filter):
    """En Windows asyncio anota cada cierre de conexión que ya está controlado.

    No son fallos de la app y llenaban el registro con «Exception in callback
    _ProactorBasePipeTransport._call_connection_lost»; los errores reales pasan.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        text = record.getMessage()
        return "_ProactorBasePipeTransport._call_connection_lost" not in text


def recent(limit: int | None = None) -> list[tuple[str, str, str]]:
    """Últimas líneas guardadas; sin límite devuelve todo el búfer."""
    with _lock:
        return list(_lines) if limit is None or limit <= 0 else list(_lines)[-limit:]


def error_count() -> int:
    """Errores de toda la sesión (acumulado, nunca decrece)."""
    with _lock:
        return _error_total


def warn_count() -> int:
    """Avisos de toda la sesión (acumulado)."""
    with _lock:
        return _warn_total


def totals() -> tuple[int, int]:
    """(errores, avisos) acumulados de la sesión."""
    with _lock:
        return _error_total, _warn_total


def reset_for_tests() -> None:
    """Vacía el búfer y los contadores (solo pruebas)."""
    global _error_total, _warn_total
    with _lock:
        _lines.clear()
        _error_total = 0
        _warn_total = 0
