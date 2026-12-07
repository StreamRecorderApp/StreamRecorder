"""Etiquetas de la Biblioteca.

Se guardan en tags.json, en la carpeta de datos, como {ruta relativa: [etiquetas]}. Las rutas son
relativas a la carpeta de grabaciones, igual que favoritos y listas, así que la biblioteca se puede
mover de carpeta sin perder las etiquetas.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

FILE = Path("tags.json")  # el motor trabaja con la carpeta de datos como directorio actual
_lock = threading.Lock()
MAX_TAGS = 20
MAX_LEN = 40


def _key(rel: str) -> str:
    return rel.replace("\\", "/").strip("/").lower()


def _clean(items) -> list[str]:
    out: list[str] = []
    for item in items if isinstance(items, list) else []:
        tag = str(item).strip()[:MAX_LEN]
        if tag and tag.lower() not in {x.lower() for x in out}:
            out.append(tag)
        if len(out) >= MAX_TAGS:
            break
    return out


def load() -> dict[str, list[str]]:
    with _lock:
        try:
            data = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, list[str]] = {}
    for rel, items in data.items():
        clean = _clean(items)
        if clean:
            out[_key(str(rel))] = clean
    return out


def _save(data: dict[str, list[str]]) -> None:
    with _lock:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        tmp.replace(FILE)


def set_tags(rel: str, items) -> list[str]:
    """Reemplaza las etiquetas de un vídeo. Devuelve las que quedaron."""
    key = _key(rel)
    clean = _clean(items)
    data = load()
    if clean:
        data[key] = clean
    else:
        data.pop(key, None)
    _save(data)
    return clean


def all_tags() -> list[str]:
    names = {tag for items in load().values() for tag in items}
    return sorted(names, key=str.lower)
