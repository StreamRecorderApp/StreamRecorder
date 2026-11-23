from datetime import datetime, timedelta, timezone
from pathlib import Path
import yaml

DEFAULT_CONFIG = {
    "paths": {
        "temp_dir": "C:\\Temp\\stream_recorder_tmp",
        "output_dir": "H:\\zzzzzzzzzzzzzzzzzz\\grabaciones",
        "ffmpeg_path": "C:\\ffmpeg\\bin\\ffmpeg.exe",
    },
    "settings": {
        "check_interval_seconds": 30,
        "max_concurrent_renders": 2,
        "grace_period_seconds": 40,
        "segment_poll_seconds": 2.0,
        "nvenc_preset": "p4",
        "nvenc_cq": 23,
        "timezone_offset_hours": 1,
        "timezone_label": "+01_00",
        # Nuevas opciones (editables desde la pestaña Ajustes)
        "merge_gap_minutes": 10,          # unir cortes del mismo modelo separados por menos de X min (0 = no unir)
        "min_recording_seconds": 60,      # descartar vídeos finales más cortos que esto (0 = no descartar)
        "min_free_gb": 20,                # pausar la grabación si queda menos espacio libre
        "recording_on_launch": "off",     # off | on | last
        "notify_on_live": True,           # avisar cuando un modelo marcado con campana empieza a emitir
        "notify_on_render": False,        # avisar cuando un vídeo final está listo
        "close_to_tray": True,            # la X de la ventana minimiza a la bandeja
        "stall_seconds": 90,              # reiniciar una grabación si no llegan segmentos en X s
        "video_codec": "h264",            # h264 | hevc | av1 (NVENC)
        "folder_per_model": True,         # guardar cada modelo en su subcarpeta
        "cleanup_max_age_days": 0,        # borrar vídeos de más de X días (0 = nunca)
        "cleanup_max_gb_per_model": 0,    # máximo de GB por modelo, borra los más antiguos (0 = sin límite)
    },
    "models": [],
}


class ConfigManager:
    def __init__(self, config_path: str | Path = "config.yaml"):
        self.config_path = Path(config_path)
        self.data: dict = {}
        self.reload()

    def reload(self) -> dict:
        if not self.config_path.exists():
            self.data = yaml.safe_load(yaml.safe_dump(DEFAULT_CONFIG))
            self.save()
        else:
            with open(self.config_path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f) or {}
            self.data = self._merge_defaults(DEFAULT_CONFIG, loaded)
        return self.data

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(self.data, f, allow_unicode=True, sort_keys=False)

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
        clean_user = username.strip().lstrip("_")
        clean_platform = platform.strip()
        return f"{clean_user}-{clean_platform}-{dt.strftime('%Y-%m-%dT%H_%M_%S')}{tz_label}"

