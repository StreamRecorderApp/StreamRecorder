"""Lista de modelos en models.yaml: el único sitio donde se guardan.

Cada modelo tiene plataforma, usuario y sus ajustes (vigilado, aviso, prioridad,
etiquetas y notas). Se puede editar a mano mientras el programa corre: el motor
recarga el archivo cuando cambia. Al escribir se citan los valores que YAML
podría confundir con booleanos o números (un usuario llamado "no", por ejemplo).
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from core.names import valid_platform, valid_username
from core.i18n import tr

PRIORITIES = {0: "baja", 1: "normal", 2: "alta"}
PRIORITY_VALUES = {
    **{name: value for value, name in PRIORITIES.items()},
    # Alias en inglés para que models.example.yaml y los archivos escritos a mano
    # acepten las mismas palabras que muestra la interfaz.
    "low": 0,
    "high": 2,
}
DEFAULT_PATH = Path("models.yaml")

# Ajustes que se pueden pisar por modelo (el resto son globales).
OVERRIDABLE = ("recording_quality", "render_mode", "video_codec", "watermark_text",
               "folder_per_model", "filename_template", "download_posts")


def clean_settings(raw) -> dict:
    """Ajustes por modelo: solo las claves permitidas y valores con sentido."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for key in OVERRIDABLE:
        if key not in raw or raw[key] is None:
            continue
        val = raw[key]
        if key in ("folder_per_model", "download_posts"):
            if isinstance(val, bool):
                out[key] = val
            else:
                text = str(val).strip().lower()
                if text in ("1", "true", "on", "yes", "si", "sí"):
                    out[key] = True
                elif text in ("0", "false", "off", "no"):
                    out[key] = False
            continue
        text = str(val).strip()[:200]
        if text:
            out[key] = text
    return out

HEADER = (
    "# Modelos que vigila StreamRecorder. Se puede editar a mano.\n"
    "# enabled: false = pausado   priority: alta | normal | baja\n"
)


def model_key(platform: str, username: str) -> str:
    return f"{platform.strip().lower()}::{username.strip().lower()}"


def split_key(key: str) -> tuple[str, str]:
    platform, _, username = key.partition("::")
    return platform, username


@dataclass
class Model:
    platform: str
    username: str
    enabled: bool = True
    notify: bool = False
    priority: int = 1
    tags: list[str] = field(default_factory=list)
    notes: str = ""
    settings: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        return model_key(self.platform, self.username)

    def to_target(self) -> dict:
        """Forma que espera el bucle de vigilancia de main.py."""
        return {"platform": self.platform, "username": self.username, "enabled": self.enabled}

    def to_yaml(self) -> dict:
        data = {
            "platform": self.platform,
            "username": self.username,
            "enabled": self.enabled,
            "notify": self.notify,
            "priority": PRIORITIES.get(self.priority, "normal"),
        }
        if self.tags:
            data["tags"] = list(self.tags)
        if self.notes:
            data["notes"] = self.notes
        if self.settings:
            data["settings"] = dict(self.settings)
        return data


class ModelsStore:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._models: list[Model] = []
        self._mtime: int | None = None
        self.reload()

    # ---------------------------------------------------------------- lectura
    def reload(self) -> None:
        with self._lock:
            try:
                self._mtime = self.path.stat().st_mtime_ns
            except OSError:
                self._mtime = None
            if not self.path.exists():
                self._models = []
                return
            try:
                data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError):
                return  # un archivo a medio editar no borra la lista en memoria
            self._models = self._parse(data)

    def reload_if_changed(self) -> None:
        """Recarga si alguien editó el archivo a mano (el motor lo llama en cada vuelta)."""
        try:
            mtime = self.path.stat().st_mtime_ns
        except OSError:
            mtime = None
        if mtime != self._mtime:
            self.reload()

    @staticmethod
    def _parse(data) -> list[Model]:
        raw = data.get("models") if isinstance(data, dict) else data
        out: list[Model] = []
        seen: set[str] = set()
        for item in raw or []:
            if not isinstance(item, dict):
                continue
            platform = str(item.get("platform") or "").strip()
            username = str(item.get("username") or "").strip()
            if not platform or not username:
                continue
            # Un nombre con separadores o `..` acabaría creando carpetas fuera de la biblioteca.
            if not valid_platform(platform) or not valid_username(username):
                continue
            key = model_key(platform, username)
            if key in seen:
                continue
            seen.add(key)
            priority = item.get("priority", 1)
            if isinstance(priority, str):
                priority = PRIORITY_VALUES.get(priority.strip().lower(), 1)
            try:
                priority = max(0, min(2, int(priority)))
            except (TypeError, ValueError):
                priority = 1
            out.append(Model(
                platform=platform,
                username=username,
                enabled=bool(item.get("enabled", True)),
                notify=bool(item.get("notify", False)),
                priority=priority,
                tags=[str(tag) for tag in item.get("tags") or []],
                notes=str(item.get("notes") or ""),
                settings=clean_settings(item.get("settings")),
            ))
        return out

    # ---------------------------------------------------------------- escritura
    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            text = tr(HEADER) + yaml.safe_dump(
                {"models": [m.to_yaml() for m in self._models]},
                sort_keys=False,
                allow_unicode=True,
                default_flow_style=False,
            )
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self.path)
            self._mtime = self.path.stat().st_mtime_ns

    # ---------------------------------------------------------------- consulta
    def all(self) -> list[Model]:
        return list(self._models)

    def enabled(self) -> list[Model]:
        return [m for m in self._models if m.enabled]

    def find(self, platform: str, username: str) -> Model | None:
        key = model_key(platform, username)
        return next((m for m in self._models if m.key == key), None)

    def has(self, platform: str, username: str) -> bool:
        return self.find(platform, username) is not None

    def get(self, key: str) -> Model | None:
        platform, username = split_key(key)
        return self.find(platform, username)

    # ---------------------------------------------------------------- cambios
    def add(self, platform: str, username: str) -> Model:
        platform, username = platform.strip(), username.strip()
        if not valid_platform(platform) or not valid_username(username):
            raise ValueError(tr("Nombre de usuario o plataforma no válido."))
        with self._lock:
            existing = self.find(platform, username)
            if existing is not None:
                return existing
            model = Model(platform=platform.strip(), username=username.strip())
            self._models.append(model)
            self.save()
            return model

    def remove(self, platform: str, username: str) -> bool:
        with self._lock:
            key = model_key(platform, username)
            kept = [m for m in self._models if m.key != key]
            if len(kept) == len(self._models):
                return False
            self._models = kept
            self.save()
            return True

    def export_yaml(self) -> str:
        """La lista completa como YAML, con todos los ajustes de cada modelo."""
        with self._lock:
            return yaml.safe_dump(
                {"models": [m.to_yaml() for m in self._models]},
                sort_keys=False, allow_unicode=True, default_flow_style=False,
            )

    def import_models(self, data) -> tuple[int, int]:
        """Añade modelos desde YAML ya cargado (dict con 'models' o una lista).

        No toca los que ya existen: nunca pisa pausas, avisos ni prioridades.
        Devuelve (añadidos, omitidos porque ya estaban).
        """
        incoming = self._parse(data)
        added = skipped = 0
        with self._lock:
            have = {m.key for m in self._models}
            for m in incoming:
                if m.key in have:
                    skipped += 1
                    continue
                self._models.append(m)
                have.add(m.key)
                added += 1
            if added:
                self.save()
        return added, skipped

    def _change(self, key: str, change) -> Model | None:
        with self._lock:
            model = self.get(key)
            if model is None:
                return None
            change(model)
            self.save()
            return model

    def is_enabled(self, key: str) -> bool:
        model = self.get(key)
        return True if model is None else model.enabled

    def toggle_enabled(self, key: str) -> bool:
        def change(m: Model) -> None:
            m.enabled = not m.enabled
        model = self._change(key, change)
        return True if model is None else model.enabled

    def wants_notify(self, key: str) -> bool:
        model = self.get(key)
        return bool(model and model.notify)

    def toggle_notify(self, key: str) -> bool:
        def change(m: Model) -> None:
            m.notify = not m.notify
        model = self._change(key, change)
        return bool(model and model.notify)

    def get_priority(self, key: str) -> int:
        model = self.get(key)
        return model.priority if model else 1

    def set_priority(self, key: str, value: int) -> int:
        def change(m: Model) -> None:
            m.priority = max(0, min(2, int(value)))
        model = self._change(key, change)
        return model.priority if model else 1

    def get_settings(self, key: str) -> dict:
        model = self.get(key)
        return dict(model.settings) if model else {}

    def set_settings(self, key: str, raw) -> Model | None:
        def change(m: Model) -> None:
            m.settings = clean_settings(raw)
        return self._change(key, change)

    # ---------------------------------------------------------------- migración
    def migrate(self, parse_url, urls_path: Path, app_state_path: Path,
                config_models: list[dict] | None = None) -> bool:
        """Crea models.yaml a partir de urls.txt, config.yaml y app_state.json, una sola vez.

        `parse_url` convierte una línea de urls.txt en (plataforma, usuario). Deja
        urls.txt como urls.txt.bak para no perder nada.
        """
        if self.path.exists():
            return False
        entries: dict[str, Model] = {}

        def add(platform: str, username: str) -> None:
            platform, username = str(platform or "").strip(), str(username or "").strip()
            if platform and username:
                entries.setdefault(model_key(platform, username), Model(platform, username))

        if urls_path.exists():
            for line in urls_path.read_text(encoding="utf-8").splitlines():
                parsed = parse_url(line)
                if parsed:
                    add(parsed[0], parsed[1])
        for item in config_models or []:
            if isinstance(item, dict):
                add(str(item.get("platform") or ""), str(item.get("username") or ""))

        state: dict = {}
        if app_state_path.exists():
            try:
                state = json.loads(app_state_path.read_text(encoding="utf-8")) or {}
            except ValueError:
                state = {}
        for key in state.get("paused_models") or []:
            if key in entries:
                entries[key].enabled = False
        for key in state.get("notify_models") or []:
            if key in entries:
                entries[key].notify = True
        for key, value in (state.get("priority") or {}).items():
            if key in entries:
                try:
                    entries[key].priority = max(0, min(2, int(value)))
                except (TypeError, ValueError):
                    pass

        self._models = list(entries.values())
        self.save()
        if urls_path.exists():
            backup = urls_path.with_name(urls_path.name + ".bak")
            try:
                os.replace(urls_path, backup)
            except OSError:
                pass
        return True


_store: ModelsStore | None = None
_store_lock = threading.Lock()


def get_store(path: Path | str = DEFAULT_PATH) -> ModelsStore:
    """La lista compartida por el motor y el panel (mismo proceso)."""
    global _store
    with _store_lock:
        if _store is None:
            _store = ModelsStore(path)
        return _store
