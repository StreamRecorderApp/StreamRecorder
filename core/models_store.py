"""Lista de modelos en una base SQLite (`models.db`), indexada por clave.

Cada modelo guarda plataforma, usuario y sus ajustes (vigilado, aviso, prioridad,
etiquetas y notas). Las escrituras tocan solo la fila del modelo cambiado, así que
la lista puede crecer a miles de entradas sin reescribir ni reinterpretar un archivo
YAML completo en cada cambio.

Se mantiene compatibilidad con el antiguo `models.yaml`: si se encuentra al abrir la
base, se importa una sola vez y se guarda como `models.yaml.migrated`. La exportación
e importación siguen usando el mismo formato YAML/JSON de siempre.
"""
from __future__ import annotations

import json
import os
import sqlite3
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
DEFAULT_PATH = Path("models.db")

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

    def copy(self) -> "Model":
        return Model(
            platform=self.platform,
            username=self.username,
            enabled=self.enabled,
            notify=self.notify,
            priority=self.priority,
            tags=list(self.tags),
            notes=self.notes,
            settings=dict(self.settings),
        )


_SCHEMA = """
CREATE TABLE IF NOT EXISTS models (
    key TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    username TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    notify INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 1,
    tags TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    settings TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_COLUMNS = "platform, username, enabled, notify, priority, tags, notes, settings"
_INSERT = f"INSERT INTO models (key, {_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
_UPDATE = ("UPDATE models SET platform=?, username=?, enabled=?, notify=?, priority=?, "
           "tags=?, notes=?, settings=? WHERE key=?")


class ModelsStore:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        raw = Path(path)
        legacy: Path | None = None
        if raw.suffix.lower() in (".yaml", ".yml"):
            legacy = raw
            db_path = raw.with_suffix(".db")
        else:
            db_path = raw
            if raw.suffix.lower() in (".db", ".sqlite", ".sqlite3") and not db_path.exists():
                candidate = raw.with_suffix(".yaml")
                if candidate.exists():
                    legacy = candidate
        if legacy is not None and not legacy.exists():
            legacy = None
        self.path = db_path
        self.legacy_before = legacy
        self._lock = threading.RLock()
        self._models: list[Model] = []
        self._by_key: dict[str, Model] = {}
        self._data_version = 0
        self._revision = 0
        self._closed = False

        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=10.0)
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(_SCHEMA)
            self._conn.commit()
            if (legacy is not None and self._get_meta("seeded") != "1"
                    and self._model_count() == 0):
                self._import_legacy_yaml(legacy)
            self.reload()
            self._data_version = self._current_data_version()
        except Exception:
            self._conn.close()
            raise

    # ---------------------------------------------------------------- internos
    def _current_data_version(self) -> int:
        try:
            row = self._conn.execute("PRAGMA data_version").fetchone()
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    def _model_count(self) -> int:
        try:
            row = self._conn.execute("SELECT COUNT(*) FROM models").fetchone()
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    def _get_meta(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return str(row[0]) if row else None

    def _mark_seeded(self) -> None:
        self._conn.execute(
            "INSERT INTO meta (key, value) VALUES ('seeded', '1') "
            "ON CONFLICT(key) DO UPDATE SET value='1'"
        )

    @staticmethod
    def _row_values(model: Model) -> tuple:
        return (
            model.key,
            model.platform,
            model.username,
            int(bool(model.enabled)),
            int(bool(model.notify)),
            int(model.priority),
            json.dumps(list(model.tags), ensure_ascii=False),
            model.notes,
            json.dumps(dict(model.settings), ensure_ascii=False),
        )

    @staticmethod
    def _row_to_model(row: tuple) -> Model | None:
        platform = str(row[0] or "").strip()
        username = str(row[1] or "").strip()
        if not platform or not username:
            return None
        if not valid_platform(platform) or not valid_username(username):
            return None
        try:
            tags_raw = json.loads(row[5] or "[]")
            tags = [str(tag) for tag in tags_raw] if isinstance(tags_raw, list) else []
        except (TypeError, ValueError):
            tags = []
        try:
            settings_raw = json.loads(row[7] or "{}")
            settings = clean_settings(settings_raw)
        except (TypeError, ValueError):
            settings = {}
        try:
            priority = max(0, min(2, int(row[4])))
        except (TypeError, ValueError):
            priority = 1
        return Model(
            platform=platform,
            username=username,
            enabled=bool(row[2]),
            notify=bool(row[3]),
            priority=priority,
            tags=tags,
            notes=str(row[6] or ""),
            settings=settings,
        )

    def _import_legacy_yaml(self, legacy: Path) -> bool:
        """Pasa una sola vez el antiguo models.yaml a SQLite y lo deja como .migrated."""
        try:
            data = yaml.safe_load(legacy.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return False
        models = self._parse(data)
        try:
            with self._conn:
                self._conn.executemany(_INSERT, [self._row_values(m) for m in models])
                self._mark_seeded()
        except sqlite3.Error:
            return False
        try:
            backup = legacy.with_name(legacy.name + ".migrated")
            os.replace(legacy, backup)
        except OSError:
            pass
        self.legacy_before = None
        return True

    def _replace_all_rows(self, models: list[Model]) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM models")
            if models:
                self._conn.executemany(_INSERT, [self._row_values(m) for m in models])
            self._mark_seeded()
        self._models = list(models)
        self._by_key = {m.key: m for m in self._models}
        self._revision += 1

    # ---------------------------------------------------------------- lectura
    def reload(self) -> None:
        with self._lock:
            try:
                rows = self._conn.execute(
                    f"SELECT {_COLUMNS} FROM models ORDER BY rowid"
                ).fetchall()
            except sqlite3.Error:
                return
            out: list[Model] = []
            by_key: dict[str, Model] = {}
            for row in rows:
                model = self._row_to_model(row)
                if model is None or model.key in by_key:
                    continue
                out.append(model)
                by_key[model.key] = model
            self._models = out
            self._by_key = by_key
            self._data_version = self._current_data_version()
            self._revision += 1

    def reload_if_changed(self) -> None:
        """Recarga si otra conexión/proceso modificó la base (o si el archivo cambió)."""
        with self._lock:
            version = self._current_data_version()
            if version != self._data_version:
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
        """Vuelca toda la lista actual a la base (para migraciones/importaciones)."""
        with self._lock:
            self._replace_all_rows(list(self._models))

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                try:
                    self._conn.close()
                except sqlite3.Error:
                    pass

    # ---------------------------------------------------------------- consulta
    @property
    def revision(self) -> int:
        """Cambia con cualquier alta, baja o modificación de la lista (caché del sondeo)."""
        return self._revision

    def all(self) -> list[Model]:
        return list(self._models)

    def enabled(self) -> list[Model]:
        return [m for m in self._models if m.enabled]

    def find(self, platform: str, username: str) -> Model | None:
        return self._by_key.get(model_key(platform, username))

    def has(self, platform: str, username: str) -> bool:
        return self.find(platform, username) is not None

    def get(self, key: str) -> Model | None:
        platform, username = split_key(key)
        return self.find(platform, username)

    def count(self) -> int:
        return len(self._models)

    # ---------------------------------------------------------------- cambios
    def add(self, platform: str, username: str) -> Model:
        platform, username = platform.strip(), username.strip()
        if not valid_platform(platform) or not valid_username(username):
            raise ValueError(tr("Nombre de usuario o plataforma no válido."))
        with self._lock:
            existing = self.find(platform, username)
            if existing is not None:
                return existing
            model = Model(platform=platform, username=username)
            with self._conn:
                self._conn.execute(_INSERT, self._row_values(model))
                self._mark_seeded()
            self._models.append(model)
            self._by_key[model.key] = model
            self._revision += 1
            return model

    def remove(self, platform: str, username: str) -> bool:
        with self._lock:
            key = model_key(platform, username)
            model = self._by_key.get(key)
            if model is None:
                return False
            with self._conn:
                self._conn.execute("DELETE FROM models WHERE key=?", (key,))
                self._mark_seeded()
            self._models = [m for m in self._models if m is not model]
            self._by_key.pop(key, None)
            self._revision += 1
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
            nuevos: list[Model] = []
            new_keys: set[str] = set()
            for m in incoming:
                if m.key in self._by_key or m.key in new_keys:
                    skipped += 1
                    continue
                nuevos.append(m)
                new_keys.add(m.key)
                added += 1
            if nuevos:
                with self._conn:
                    self._conn.executemany(_INSERT, [self._row_values(m) for m in nuevos])
                    self._mark_seeded()
                for m in nuevos:
                    self._models.append(m)
                    self._by_key[m.key] = m
                self._revision += 1
        return added, skipped

    def _change(self, key: str, change) -> Model | None:
        with self._lock:
            model = self.get(key)
            if model is None:
                return None
            candidate = model.copy()
            change(candidate)
            values = self._row_values(candidate)
            try:
                with self._conn:
                    self._conn.execute(_UPDATE, (*values[1:], candidate.key))
                    self._mark_seeded()
            except sqlite3.Error:
                raise
            idx = next(i for i, m in enumerate(self._models) if m is model)
            self._models[idx] = candidate
            self._by_key[candidate.key] = candidate
            self._revision += 1
            return candidate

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
        """Crea la lista a partir de urls.txt, config.yaml y app_state.json, una sola vez.

        `parse_url` convierte una línea de urls.txt en (plataforma, usuario). Deja
        urls.txt como urls.txt.bak para no perder nada.
        """
        with self._lock:
            if self._get_meta("seeded") == "1" or self._models or self._model_count():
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

            self._replace_all_rows(list(entries.values()))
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
