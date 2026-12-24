"""Decodificación por GPU para los ffmpeg de la app (CUDA, Quick Sync, VA-API, VideoToolbox).

Grabar y unir no recodifican: los trozos se copian tal cual, así que ahí no hay nada que
mover a la gráfica. Donde sí se decodifica es al recodificar (cola de render con `render_mode`
en `nvenc`, marca de agua y «comprimir» de la biblioteca). Esa decodificación se manda a la
GPU para dejar el procesador libre (por ejemplo, mientras se juega).

Medido con un 1080p real, 1 minuto de vídeo a H.264 (tiempo de CPU de ffmpeg):

    decodificar con el procesador + libx264 ...... 63 s
    decodificar con la GPU      + libx264 ...... 53 s
    decodificar con la GPU      + NVENC ........ 0,4 s

Los fotogramas se pueden quedar en la GPU (`-hwaccel_output_format`) solo si el codificador es
del mismo fabricante y no hay filtros (los filtros de marca de agua se aplican en el
procesador). Si la GPU falla al decodificar algo, se reintenta con el procesador y se apunta
para no volver a intentarlo en esa ejecución.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

# Métodos de ffmpeg que sirven para decodificar, en orden de preferencia por plataforma.
_PREFERENCE = {
    "darwin": ("videotoolbox",),
    "win32": ("cuda", "qsv", "d3d11va", "dxva2"),
    "linux": ("vaapi", "cuda", "qsv"),
}

# Fotogramas que se quedan en la GPU: qué codificadores los aceptan directamente.
_GPU_FRAMES = {
    "cuda": ("h264_nvenc", "hevc_nvenc", "av1_nvenc"),
    "qsv": ("h264_qsv", "hevc_qsv", "av1_qsv"),
    "vaapi": ("h264_vaapi", "hevc_vaapi", "av1_vaapi"),
    "videotoolbox": ("h264_videotoolbox", "hevc_videotoolbox", "av1_videotoolbox"),
}

_VAAPI_DEVICE = "/dev/dri/renderD128"


def vaapi_device() -> str | None:
    """Nodo de render VA-API disponible (normalmente renderD128; en algunos equipos otro)."""
    if Path(_VAAPI_DEVICE).exists():
        return _VAAPI_DEVICE
    if sys.platform.startswith("linux"):
        try:
            for cand in sorted(Path("/dev/dri").glob("renderD*")):
                return str(cand)
        except OSError:
            pass
    return None

_OFF = {"off", "no", "0", "false", "cpu", "ninguna"}
_METHODS: dict[str, list[str]] = {}   # ffmpeg -> métodos que anuncia (`ffmpeg -hwaccels`)
_DISABLED: set[str] = set()           # ffmpeg cuya GPU falló en esta ejecución
_INFO: dict[str, dict] = {}           # ffmpeg -> descripción para el panel


def _hwaccels(ffmpeg: str) -> list[str]:
    """Métodos de aceleración que anuncia ese ffmpeg (una sola llamada por proceso)."""
    if ffmpeg in _METHODS:
        return _METHODS[ffmpeg]
    methods: list[str] = []
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-hwaccels"],
            capture_output=True, text=True, timeout=20,
        )
        for line in (res.stdout or "").splitlines():
            name = line.strip().lower()
            # La cabecera es "Hardware acceleration methods:"; cada método va en su línea
            if name and name.isalpha() and name != "hardware":
                methods.append(name)
    except Exception:
        pass
    _METHODS[ffmpeg] = methods
    return methods


def method(ffmpeg: str) -> str | None:
    """Método de decodificación por GPU que se va a usar, o None si no hay."""
    if ffmpeg in _DISABLED:
        return None
    have = set(_hwaccels(ffmpeg))
    for cand in _PREFERENCE.get(sys.platform, _PREFERENCE["linux"]):
        if cand not in have:
            continue
        if cand == "vaapi" and sys.platform.startswith("linux") and not vaapi_device():
            continue  # sin tarjeta expuesta en /dev/dri no hay VA-API
        return cand
    return None


def decode_args(ffmpeg: str, setting: str = "auto", encoder: str = "",
                has_filters: bool = False) -> list[str]:
    """Argumentos para poner antes de `-i` (entrada).

    `encoder` y `has_filters` deciden si los fotogramas se quedan en la GPU: solo se quedan
    si el codificador es del mismo fabricante y no hay filtros que necesiten memoria normal.
    """
    if str(setting or "auto").strip().lower() in _OFF:
        return []
    chosen = method(ffmpeg)
    if not chosen:
        return []
    if chosen == "vaapi":
        args = ["-vaapi_device", vaapi_device() or _VAAPI_DEVICE, "-hwaccel", "vaapi"]
    else:
        args = ["-hwaccel", chosen]
    if encoder and not has_filters and encoder in _GPU_FRAMES.get(chosen, ()):
        args += ["-hwaccel_output_format", chosen]
    return args


def disable(ffmpeg: str) -> None:
    """La GPU falló decodificando: no se vuelve a intentar con ese ffmpeg en esta ejecución."""
    _DISABLED.add(ffmpeg)


def reset() -> None:
    """Olvida lo detectado y los fallos (pruebas y cambio de ffmpeg)."""
    _METHODS.clear()
    _DISABLED.clear()
    _INFO.clear()


def _gpu_name() -> str:
    """Nombre de la tarjeta NVIDIA, si `nvidia-smi` está disponible."""
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        lines = [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()]
        if lines:
            return lines[0]
    except Exception:
        pass
    return ""


def describe(ffmpeg: str) -> dict:
    """Resumen para el panel: método elegido, tarjeta y métodos disponibles."""
    if ffmpeg in _INFO:
        return _INFO[ffmpeg]
    info = {
        "method": method(ffmpeg) or "",
        "name": _gpu_name(),
        "available": _hwaccels(ffmpeg),
    }
    _INFO[ffmpeg] = info
    return info
