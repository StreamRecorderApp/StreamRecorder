"""Estado de la sesión (no es configuración): modo solo y si la grabación estaba activa.

Los ajustes de cada modelo (pausado, aviso, prioridad) viven en models.yaml
(core/models_store.py).
"""
from __future__ import annotations

import json
from pathlib import Path


def model_key(platform: str, username: str) -> str:
    return f"{platform.strip().lower()}::{username.strip().lower()}"


class AppState:
    def __init__(self, path: Path | str = "app_state.json"):
        self.path = Path(path)
        # Modo solo: si tiene algo, solo se vigilan estos modelos (el resto conserva su estado)
        self.focus_models: set[str] = set()
        self.recording_was_on = False
        self.language: str | None = None
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.focus_models = set(data.get("focus_models", []))
        self.recording_was_on = bool(data.get("recording_was_on", False))
        lang = str(data.get("language") or "").strip().lower()
        self.language = lang if lang in ("es", "en") else None

    def save(self) -> None:
        data = {
            "focus_models": sorted(self.focus_models),
            "recording_was_on": self.recording_was_on,
        }
        if self.language:
            data["language"] = self.language
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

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

    def add_focus(self, key: str) -> bool:
        """Añade `key` al modo solo (si ya estaba, no cambia nada). Devuelve True si lo añadió."""
        if key in self.focus_models:
            return False
        self.focus_models.add(key)
        self.save()
        return True

    def clear_focus(self) -> None:
        if self.focus_models:
            self.focus_models.clear()
            self.save()

    def forget(self, key: str) -> None:
        self.focus_models.discard(key)
        self.save()

    def set_recording_was_on(self, value: bool) -> None:
        if self.recording_was_on != value:
            self.recording_was_on = value
            self.save()

    def set_language(self, value: str) -> None:
        code = str(value or "").strip().lower()
        if code not in ("es", "en"):
            return
        if self.language != code:
            self.language = code
            self.save()
