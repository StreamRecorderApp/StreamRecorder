from datetime import datetime, timedelta, timezone
import contextlib
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import yaml

from core.filenames import DEFAULT_FILENAME_TEMPLATE, format_filename as _format_filename
from core.names import safe_component


def bundled_ffmpeg() -> str | None:
    """ffmpeg que viene dentro del programa (la app indica su carpeta en SR_FFMPEG_DIR)."""
    folder = os.environ.get("SR_FFMPEG_DIR")
    if not folder:
        return None
    for name in ("ffmpeg.exe", "ffmpeg"):
        exe = Path(folder) / name
        if exe.is_file():
            return str(exe)
    return None


def proxy_url(settings: dict | None) -> str:
    """Proxy para las conexiones salientes (vacío = conexión directa)."""
    return str((settings or {}).get("proxy_url") or "").strip()


def ffmpeg_proxy_args(settings: dict | None) -> list[str]:
    """Opción de ffmpeg para descargar la emisión a través del proxy, si hay uno."""
    proxy = proxy_url(settings)
    return ["-http_proxy", proxy] if proxy else []


def platform_paths() -> dict:
    """Carpetas por defecto de este sistema (cada SO tiene las suyas)."""
    home = Path.home()
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        temp = local / "StreamRecorder" / "temp"
        output = home / "Videos" / "StreamRecorder"
    elif sys.platform == "darwin":
        temp = home / "Library" / "Caches" / "StreamRecorder" / "temp"
        output = home / "Movies" / "StreamRecorder"
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
        videos = Path(os.environ.get("XDG_VIDEOS_DIR") or home / "Videos")
        temp = cache / "StreamRecorder" / "temp"
        output = videos / "StreamRecorder"
    return {
        "temp_dir": str(temp),
        "output_dir": str(output),
        "ffmpeg_path": "ffmpeg",
        # Carpetas temporales usadas antes: si quedan sesiones a medias al cambiar la
        # carpeta, la recuperación de huérfanos las sigue revisando hasta vaciarlas.
        "previous_temp_dirs": [],
    }


def foreign_path(value: str) -> bool:
    """True si la ruta es de otro sistema y aquí no puede existir (H:\\... en macOS, /... en Windows)."""
    if not value:
        return False
    if os.name == "nt":
        return value.startswith("/") and not value.startswith("//")
    if re.match(r"^[A-Za-z]:[\\/]", value):
        return True
    return value.startswith("\\\\")  # ruta de red \\servidor\...


DEFAULT_CONFIG = {
    "paths": platform_paths(),
    "settings": {
        "check_interval_seconds": 30,
        # Cada cuánto se actualizan los espectadores (independiente de check_interval_seconds;
        # 0 = en cada ciclo). No cambia cada cuánto se comprueban los canales.
        "viewers_refresh_seconds": 30,
        "max_concurrent_renders": 2,
        "max_concurrent_recordings": 0,
        "recording_quality": "best",     # best | bitrate | tope de altura (720p, 1080p...)
        "render_mode": "copy",
        "hwaccel": "auto",               # auto | off: decodificar con la GPU al recodificar
        "grace_period_seconds": 40,
        "segment_poll_seconds": 2.0,
        "nvenc_preset": "p4",
        "nvenc_cq": 23,
        "timezone_offset_hours": 1,
        "timezone_label": "+01_00",
        # Nuevas opciones (editables desde la pestaña Ajustes)
        "merge_gap_minutes": 10,          # unir cortes del mismo modelo separados por menos de X min (0 = no unir)
        "min_recording_seconds": 0,       # descartar vídeos finales más cortos que esto (0 = no descartar)
        "min_free_gb": 20,                # pausar la grabación si queda menos espacio libre
        "recording_on_launch": "off",     # off | on | last
        "notify_on_live": True,           # avisar cuando un modelo marcado con campana empieza a emitir
        "focus_new_models": False,        # al añadir una modelo con el modo solo activo, incluirla en él
        "notify_on_render": False,        # avisar cuando un vídeo final está listo
        "close_to_tray": True,            # la X de la ventana minimiza a la bandeja
        "stall_seconds": 90,              # reiniciar una grabación si no llegan segmentos en X s
        "video_codec": "h264",            # h264 | hevc | av1 (codificador GPU o CPU)
        "watermark_text": "",             # marca de agua en el vídeo final (vacío = sin marca)
        "filename_template": DEFAULT_FILENAME_TEMPLATE,  # nombre del vídeo final; vacío = plantilla por defecto
        "folder_per_model": True,         # guardar cada modelo en su subcarpeta
        "cleanup_max_age_days": 0,        # borrar vídeos de más de X días (0 = nunca)
        "cleanup_max_gb_per_model": 0,    # máximo de GB por modelo, borra los más antiguos (0 = sin límite)
        "update_channel": "stable",      # stable | beta (las betas incluyen pre-lanzamientos)
        "proxy_url": "",                 # proxy para las conexiones salientes (vacío = directo)
        "dns_servers": "",               # DNS propios para las descargas (vacío = los del sistema)
        "webhook_url": "",               # URL de webhook para los avisos (vacío = desactivado)
        "webhook_template": '{"content": "{title}: {message}"}',  # cuerpo JSON con marcadores
        "record_schedule_enabled": False,  # grabar solo dentro de un horario
        "record_schedule_from": "00:00",   # inicio de la ventana (HH:MM)
        "record_schedule_to": "08:00",     # fin de la ventana (HH:MM); puede cruzar la medianoche
        "post_action_command": "",        # comando a ejecutar cuando un vídeo final está listo
        "telegram_bot_token": "",         # bot de Telegram para controlar la app desde el móvil
        "telegram_chat_id": "",           # chat autorizado (vacío = cualquiera que escriba al bot)
        "low_priority": True,             # motor y ffmpeg con prioridad baja (no quitan fps a juegos)
        "download_posts": False,          # descargar automáticamente posts públicos de cada modelo
        "posts_redownload_missing": False,  # volver a bajar posts borrados manualmente
        "viewers_exact": False,            # mostrar número exacto de espectadores (si no, 2.3K)
    },
    "models": [],
}


class ConfigManager:
    def __init__(self, config_path: str | Path = "config.yaml"):
        self.config_path = Path(config_path)
        self.data: dict = {}
        self._last_stat: tuple[int, int] | None = None
        self._last_check = 0.0
        self.reload()

    def _file_stat(self) -> tuple[int, int] | None:
        try:
            st = self.config_path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def reload(self) -> dict:
        if not self.config_path.exists():
            new_data = yaml.safe_load(yaml.safe_dump(DEFAULT_CONFIG))
            needs_save = True
        else:
            with open(self.config_path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f) or {}
            new_data = self._merge_defaults(DEFAULT_CONFIG, loaded)
            needs_save = False
        # Resolve on the new dict before publishing it, so readers never see a partial
        # snapshot and never observe in-place mutations of the dict they hold.
        changed = self._resolve_paths(new_data)
        self._resolve_ffmpeg(new_data)
        self.data = new_data
        if needs_save or changed:
            self.save()
        self._last_stat = self._file_stat()
        self._last_check = time.monotonic()
        return self.data

    def reload_if_changed(self, max_age: float = 2.0) -> dict:
        """Recarga solo si el archivo cambió o pasó `max_age` desde la última comprobación."""
        now = time.monotonic()
        if self.data and self._last_stat is not None and now - self._last_check < max_age:
            return self.data
        stat = self._file_stat()
        self._last_check = now
        if not self.data or stat != self._last_stat:
            return self.reload()
        return self.data

    def _resolve_paths(self, data: dict | None = None) -> bool:
        """Rutas de otro sistema (una config copiada de Windows a macOS, o al revés) -> las de este.
        Devuelve True si cambió algo, para guardarlo."""
        data = self.data if data is None else data
        paths = data.setdefault("paths", {})
        defaults = platform_paths()
        changed = False
        for key in ("temp_dir", "output_dir"):
            current = str(paths.get(key) or "").strip()
            if not current or foreign_path(current):
                if paths.get(key) != defaults[key]:
                    paths[key] = defaults[key]
                    changed = True
        return changed

    def _resolve_ffmpeg(self, data: dict | None = None) -> None:
        """Ruta vacía, de otro sistema o que no existe -> ffmpeg integrado (si lo hay)."""
        data = self.data if data is None else data
        paths = data.setdefault("paths", {})
        current = str(paths.get("ffmpeg_path") or "").strip()
        if foreign_path(current):
            current = paths["ffmpeg_path"] = "ffmpeg"
        bundled = bundled_ffmpeg()
        if bundled and (not current or not Path(current).is_file()):
            paths["ffmpeg_path"] = bundled

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        data = self.data
        bundled = bundled_ffmpeg()
        if bundled and str(data.get("paths", {}).get("ffmpeg_path")) == bundled:
            # se guarda vacío = "integrado", así sigue valiendo aunque se reinstale en otra carpeta
            data = {**data, "paths": {**data["paths"], "ffmpeg_path": ""}}
        # Escritura atómica: si el programa se cierra a mitad (o el disco falla), el archivo
        # bueno de antes sigue intacto en vez de quedar truncado.
        fd, tmp_name = tempfile.mkstemp(
            prefix=self.config_path.name + ".", suffix=".tmp", dir=str(self.config_path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, self.config_path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise

    def _merge_defaults(self, defaults: dict, overrides: dict) -> dict:
        result = {}
        for key, val in defaults.items():
            if isinstance(val, dict) and isinstance(overrides.get(key), dict):
                result[key] = self._merge_defaults(val, overrides[key])
            else:
                result[key] = overrides.get(key, val)
        return result

    def get_models(self, enabled_only: bool = True) -> list[dict]:
        models = self.data.get("models", [])
        if enabled_only:
            return [m for m in models if m.get("enabled", True)]
        return models

    def format_session_name(self, username: str, platform: str, start_dt: datetime | None = None) -> str:
        tz_hours = int(self.data["settings"].get("timezone_offset_hours", 1))
        tz_label = self.data["settings"].get("timezone_label", "+01_00")
        tz = timezone(timedelta(hours=tz_hours))
        dt = start_dt.astimezone(tz) if start_dt else datetime.now(tz)
        # Nunca se usa el nombre tal cual como archivo: se limpia para que no pueda contener
        # separadores de ruta ni empezar por punto.
        clean_user = safe_component(username, "modelo")
        clean_platform = safe_component(platform, "plataforma")
        return f"{clean_user}-{clean_platform}-{dt.strftime('%Y-%m-%dT%H_%M_%S')}{tz_label}"

    def format_filename(self, username: str, platform: str, start_dt: datetime | None = None,
                        template: str | None = None) -> str:
        """Nombre final del vídeo según `filename_template` (incluye `.mp4`)."""
        st = self.data["settings"]
        chosen = st.get("filename_template", DEFAULT_FILENAME_TEMPLATE) if template is None else template
        return _format_filename(chosen, username, platform, start_dt, st)

