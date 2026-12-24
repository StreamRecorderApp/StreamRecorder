"""Codificación por GPU con ffmpeg: NVIDIA NVENC, AMD AMF, Intel Quick Sync,
VA-API (Linux) y Apple VideoToolbox (macOS), con vuelta automática a CPU.

`candidates()` mira qué codificadores trae el ffmpeg, prueba (y cachea) los de
hardware en orden de preferencia para la plataforma y deja al final los de CPU.
Así en un equipo con varias gráficas (por ejemplo NVIDIA + iGPU AMD) se usa la
primera que funcione de verdad y, si algo falla, se prueba la siguiente sin
perder la grabación.
"""
from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import threading

from core import hwaccel

CODEC_KEYS = ("h264", "hevc", "av1")

# Se mantiene el mapa histórico de NVENC para ajustes y código antiguos.
CODECS = {
    "h264": ("h264_nvenc", []),
    "hevc": ("hevc_nvenc", ["-tag:v", "hvc1"]),
    "av1": ("av1_nvenc", []),
}

_FAMILY_SUFFIXES = (
    ("_nvenc", "nvenc"),
    ("_amf", "amf"),
    ("_qsv", "qsv"),
    ("_vaapi", "vaapi"),
    ("_videotoolbox", "videotoolbox"),
)

_ENCODERS = {
    "nvenc": {"h264": "h264_nvenc", "hevc": "hevc_nvenc", "av1": "av1_nvenc"},
    "amf": {"h264": "h264_amf", "hevc": "hevc_amf", "av1": "av1_amf"},
    "qsv": {"h264": "h264_qsv", "hevc": "hevc_qsv", "av1": "av1_qsv"},
    "vaapi": {"h264": "h264_vaapi", "hevc": "hevc_vaapi", "av1": "av1_vaapi"},
    "videotoolbox": {
        "h264": "h264_videotoolbox",
        "hevc": "hevc_videotoolbox",
        "av1": "av1_videotoolbox",
    },
}

_FAMILY_NAMES = {
    "nvenc": "NVENC",
    "amf": "AMF",
    "qsv": "Quick Sync",
    "vaapi": "VA-API",
    "videotoolbox": "VideoToolbox",
    "cpu": "CPU",
}

_PREFERENCE = {
    "darwin": ("videotoolbox",),
    "win32": ("nvenc", "amf", "qsv"),
    "linux": ("nvenc", "vaapi", "qsv", "amf"),
}

_CPU_ENCODERS = {
    "h264": ("libx264",),
    "hevc": ("libx265", "libx264"),
    "av1": ("libsvtav1", "libaom-av1", "libx265", "libx264"),
}

_ENCODER_LINE = re.compile(r"^\s*[VAS][A-Z.]{5}\s+(\S+)")
_PROBE_TIMEOUT = 10

_LOCK = threading.RLock()
_AVAILABLE: dict[str, frozenset[str]] = {}
_PROBED: dict[tuple[str, str], bool] = {}


def reset() -> None:
    """Olvida lo detectado (pruebas o cambio de ffmpeg)."""
    with _LOCK:
        _AVAILABLE.clear()
        _PROBED.clear()


def _platform_key() -> str:
    if sys.platform.startswith("win"):
        return "win32"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def families() -> list[str]:
    """Familias de codificadores por GPU en orden de preferencia de esta plataforma."""
    return list(_PREFERENCE.get(_platform_key(), _PREFERENCE["linux"]))


def family(encoder: str) -> str:
    name = str(encoder or "").lower()
    for suffix, fam in _FAMILY_SUFFIXES:
        if name.endswith(suffix):
            return fam
    return "cpu"


def label(encoder: str) -> str:
    fam = family(encoder)
    return _FAMILY_NAMES.get(fam, fam.upper())


def codec_of(encoder: str) -> str:
    name = str(encoder or "").lower()
    if name in ("libx264",) or name.startswith("h264_"):
        return "h264"
    if name in ("libx265",) or name.startswith("hevc_"):
        return "hevc"
    if name in ("libsvtav1", "libaom-av1") or name.startswith("av1_"):
        return "av1"
    return "h264"


def extra_args(encoder: str) -> list[str]:
    """Etiqueta hvc1 en HEVC para que lo reproduzcan Windows y Apple."""
    if codec_of(encoder) == "hevc":
        return ["-tag:v", "hvc1"]
    return []


def available_encoders(ffmpeg: str) -> frozenset[str]:
    """Nombres de codificadores que trae compilados ese ffmpeg (una vez por proceso)."""
    with _LOCK:
        cached = _AVAILABLE.get(ffmpeg)
        if cached is not None:
            return cached
    names: set[str] = set()
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        for line in (res.stdout or "").splitlines():
            match = _ENCODER_LINE.match(line)
            if match:
                names.add(match.group(1))
    except Exception:
        pass
    frozen = frozenset(names)
    with _LOCK:
        _AVAILABLE[ffmpeg] = frozen
    return frozen


def _preset_index(preset: object) -> int:
    match = re.match(r"^p([1-7])$", str(preset or "").strip().lower())
    return int(match.group(1)) if match else 4


def _cq(cq: object) -> int:
    try:
        value = int(float(cq))
    except (TypeError, ValueError):
        value = 23
    return max(1, min(51, value))


def _apple_silicon() -> bool:
    return sys.platform == "darwin" and platform.machine().lower() in ("arm64", "aarch64")


def encode_arg_variants(encoder: str, preset: object = "p4", cq: object = 23) -> list[list[str]]:
    """Argumentos de calidad del codificador. Varias opciones = se prueban en orden."""
    quality = _cq(cq)
    fam = family(encoder)
    if fam == "nvenc":
        return [["-preset", f"p{_preset_index(preset)}", "-rc", "vbr", "-cq", str(quality)]]
    if fam == "amf":
        idx = _preset_index(preset)
        mode = "speed" if idx <= 3 else ("balanced" if idx == 4 else "quality")
        base = ["-rc", "cqp", "-qp_i", str(quality), "-qp_p", str(quality)]
        return [["-quality", mode, *base], base]
    if fam == "qsv":
        presets = {1: "veryfast", 2: "faster", 3: "fast", 4: "medium",
                   5: "slow", 6: "slower", 7: "veryslow"}
        return [["-preset", presets[_preset_index(preset)], "-global_quality", str(quality)]]
    if fam == "vaapi":
        return [["-rc_mode", "CQP", "-qp", str(quality)]]
    if fam == "videotoolbox":
        bitrate = ["-b:v", "6M"]
        if _apple_silicon():
            # En Apple Silicon VideoToolbox admite calidad constante (q:v 1..100).
            return [["-q:v", str(max(1, min(100, 100 - quality)))], bitrate]
        # En Macs Intel el modo de calidad constante no está disponible.
        return [bitrate]
    if encoder == "libx265":
        return [["-preset", "fast", "-crf", str(quality)]]
    if encoder == "libsvtav1":
        return [["-preset", "8", "-crf", str(quality)]]
    if encoder == "libaom-av1":
        return [["-cpu-used", "6", "-b:v", "0", "-crf", str(quality)]]
    if encoder == "libx264":
        return [["-preset", "veryfast", "-crf", str(quality)]]
    return []


def input_args(encoder: str, hw_args: list[str] | None = None) -> list[str]:
    """Argumentos previos a `-i`: añade el dispositivo VA-API si hace falta."""
    args = list(hw_args or [])
    if family(encoder) == "vaapi" and "-vaapi_device" not in args:
        device = hwaccel.vaapi_device()
        if device:
            args = ["-vaapi_device", device, *args]
    return args


def video_filter(encoder: str, vf: str | None = None,
                 hw_args: list[str] | None = None) -> str | None:
    """Filtro de vídeo final: VA-API necesita subir los fotogramas a la GPU."""
    if family(encoder) != "vaapi":
        return vf
    args = list(hw_args or [])
    hw_frames = any(
        args[i] == "-hwaccel_output_format" and args[i + 1] == "vaapi"
        for i in range(len(args) - 1)
    )
    if hw_frames:
        return vf
    upload = "format=nv12,hwupload"
    return f"{vf},{upload}" if vf else upload


def _probe(ffmpeg: str, encoder: str) -> bool:
    key = (ffmpeg, encoder)
    with _LOCK:
        if key in _PROBED:
            return _PROBED[key]
    fam = family(encoder)
    variants = encode_arg_variants(encoder, "p4", 23)
    ok = False
    if variants:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
        if fam == "vaapi":
            device = hwaccel.vaapi_device()
            if not device or not sys.platform.startswith("linux"):
                with _LOCK:
                    _PROBED[key] = False
                return False
            cmd.extend(["-vaapi_device", device])
        cmd.extend([
            "-f", "lavfi", "-i", "color=c=black:s=640x360:r=30:d=0.2",
            "-frames:v", "2", "-an",
        ])
        if fam == "vaapi":
            cmd.extend(["-vf", "format=nv12,hwupload"])
        # En VideoToolbox se prueba con bitrate, que funciona también en Macs Intel.
        probe_args = variants[-1] if fam == "videotoolbox" else variants[0]
        cmd.extend(["-c:v", encoder, *probe_args, "-f", "null", "-"])
        try:
            res = subprocess.run(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=_PROBE_TIMEOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            ok = res.returncode == 0
        except Exception:
            ok = False
    with _LOCK:
        _PROBED[key] = ok
    return ok


def candidates(ffmpeg: str, codec: str = "h264") -> list[tuple[str, list[str]]]:
    """Codificadores a intentar en orden: hardware utilizable y luego CPU."""
    codec = codec if codec in CODEC_KEYS else "h264"
    available = available_encoders(ffmpeg)
    compiled_hw: list[str] = []
    for fam in families():
        encoder = _ENCODERS.get(fam, {}).get(codec)
        if not encoder:
            continue
        if available and encoder not in available:
            continue
        if fam == "vaapi" and not (sys.platform.startswith("linux") and hwaccel.vaapi_device()):
            continue
        compiled_hw.append(encoder)

    hardware: list[str] = []
    if compiled_hw:
        first = len(compiled_hw)
        for i, encoder in enumerate(compiled_hw):
            if _probe(ffmpeg, encoder):
                first = i
                break
        hardware = compiled_hw[first:]

    result: list[tuple[str, list[str]]] = [(enc, extra_args(enc)) for enc in hardware]
    cpu = [enc for enc in _CPU_ENCODERS.get(codec, ()) if not available or enc in available]
    if not cpu and not available:
        cpu = list(_CPU_ENCODERS.get(codec, ()))
    result.extend((enc, extra_args(enc)) for enc in cpu)
    if not result:
        enc, extra = CODECS[codec]
        result = [(enc, list(extra)), ("libx264", extra_args("libx264"))]
    return result


def fallbacks(ffmpeg: str, encoder: str) -> list[tuple[str, list[str]]]:
    """Codificadores que probar después de que `encoder` falle."""
    options = candidates(ffmpeg, codec_of(encoder))
    names = [name for name, _ in options]
    if encoder in names:
        return options[names.index(encoder) + 1:]
    return [(name, extra) for name, extra in options if name != encoder]
