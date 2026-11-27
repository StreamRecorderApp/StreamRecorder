"""Vídeos favoritos de la Biblioteca.

Se guardan en favorites.json, en la carpeta de datos (junto a config.yaml), como rutas relativas a
la carpeta de grabaciones. Un favorito nunca se borra en la limpieza automática.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

FILE = Path("favorites.json")  # el motor trabaja con la carpeta de datos como directorio actual
_lock = threading.Lock()


def _key(rel: str) -> str:
    return rel.replace("\\", "/").strip("/").lower()


def load() -> set[str]:
    with _lock:
        try:
            return {_key(p) for p in json.loads(FILE.read_text(encoding="utf-8"))}
        except (OSError, ValueError, TypeError):
            return set()


def is_fav(rel: str, favs: set[str] | None = None) -> bool:
    return _key(rel) in (favs if favs is not None else load())


def set_fav(rel: str, on: bool) -> bool:
    favs = load()
    k = _key(rel)
    if on:
        favs.add(k)
    else:
        favs.discard(k)
    with _lock:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(favs), indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(FILE)
    return on


def absolute_set(output_dir: Path) -> set[str]:
    """Favoritos como rutas absolutas en minúsculas (para comparar con los vídeos en disco)."""
    base = output_dir.resolve()
    return {str((base / k).resolve()).lower() for k in load()}
