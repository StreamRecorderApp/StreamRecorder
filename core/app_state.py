"""Estado persistente de la app (no es configuración): modelos pausados, avisos por modelo, etc."""
from __future__ import annotations

import json
from pathlib import Path


def model_key(platform: str, username: str) -> str:
    return f"{platform.strip().lower()}::{username.strip().lower()}"


class AppState:
    def __init__(self, path: Path | str = "app_state.json"):
        self.path = Path(path)
        self.paused_models: set[str] = set()
        self.notify_models: set[str] = set()
        # Modo solo: si tiene algo, solo se vigilan estos modelos (el resto conserva su estado)
        self.focus_models: set[str] = set()
        # Prioridad por modelo: 2 alta, 1 normal (por defecto, no se guarda), 0 baja
        self.priority: dict[str, int] = {}
        self.recording_was_on = False
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.paused_models = set(data.get("paused_models", []))
        self.notify_models = set(data.get("notify_models", []))
        self.focus_models = set(data.get("focus_models", []))
        try:
            self.priority = {k: int(v) for k, v in (data.get("priority") or {}).items() if int(v) in (0, 2)}
        except (TypeError, ValueError, AttributeError):
            self.priority = {}
        self.recording_was_on = bool(data.get("recording_was_on", False))

    def save(self) -> None:
        data = {
            "paused_models": sorted(self.paused_models),
            "notify_models": sorted(self.notify_models),
            "focus_models": sorted(self.focus_models),
            "priority": dict(sorted(self.priority.items())),
            "recording_was_on": self.recording_was_on,
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def is_paused(self, key: str) -> bool:
        return key in self.paused_models

    def in_focus(self, key: str) -> bool:
        """True si se debe vigilar según el modo solo (sin modo solo, todos)."""
        return not self.focus_models or key in self.focus_models

    def toggle_focus(self, key: str) -> bool:
        if key in self.focus_models:
            self.focus_models.discard(key)
        else:
            self.focus_models.add(key)
        self.save()
        return key in self.focus_models

    def clear_focus(self) -> None:
        if self.focus_models:
            self.focus_models.clear()
            self.save()

    def get_priority(self, key: str) -> int:
        return self.priority.get(key, 1)

    def set_priority(self, key: str, value: int) -> int:
        value = max(0, min(2, int(value)))
        if value == 1:
            self.priority.pop(key, None)
        else:
            self.priority[key] = value
        self.save()
        return value

    def wants_notify(self, key: str) -> bool:
        return key in self.notify_models

    def toggle_paused(self, key: str) -> bool:
        if key in self.paused_models:
            self.paused_models.discard(key)
        else:
            self.paused_models.add(key)
        self.save()
        return key in self.paused_models

    def toggle_notify(self, key: str) -> bool:
        if key in self.notify_models:
            self.notify_models.discard(key)
        else:
            self.notify_models.add(key)
        self.save()
        return key in self.notify_models

    def forget(self, key: str) -> None:
        self.paused_models.discard(key)
        self.notify_models.discard(key)
        self.focus_models.discard(key)
        self.priority.pop(key, None)
        self.save()

    def set_recording_was_on(self, value: bool) -> None:
        if self.recording_was_on != value:
            self.recording_was_on = value
            self.save()
