"""Vídeos ya vistos (para el filtro «Sin ver» de la Biblioteca).

watched.json en la carpeta de datos: lista de rutas relativas (en minúsculas) a la carpeta de
grabaciones. El reproductor marca un vídeo como visto cuando se ha visto un rato.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

FILE = Path("watched.json")
_lock = threading.Lock()


def _key(rel: str) -> str:
    return rel.replace("\\", "/").strip("/").lower()


def load() -> set[str]:
    with _lock:
        try:
            return {_key(p) for p in json.loads(FILE.read_text(encoding="utf-8"))}
        except (OSError, ValueError, TypeError):
            return set()


def mark(rels: list[str], on: bool = True) -> int:
    seen = load()
    before = len(seen)
    for r in rels:
        (seen.add if on else seen.discard)(_key(r))
    if len(seen) != before:
        with _lock:
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(sorted(seen), indent=0, ensure_ascii=False), encoding="utf-8")
            tmp.replace(FILE)
    return len(seen) - before
