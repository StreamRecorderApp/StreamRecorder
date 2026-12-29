"""Etiquetas automáticas de los modelos, sacadas de su perfil público.

Se guardan aparte de `models.db` y de las etiquetas de la Biblioteca, en
`auto_tags.json` dentro de la carpeta de datos: {clave del modelo: [etiquetas]}.
Nunca pisan las etiquetas que escribe el usuario; solo se muestran y se filtran
junto a ellas cuando la interfaz lo pide.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

FILE = Path("auto_tags.json")  # el motor trabaja con la carpeta de datos como directorio actual
_lock = threading.Lock()
_cache: dict = {"path": None, "sig": None, "data": {}}
MAX_TAGS = 12
MAX_LEN = 30


def _key(key: str) -> str:
    return str(key or "").strip().lower()


def _clean(items) -> list[str]:
    out: list[str] = []
    for item in items if isinstance(items, list) else []:
        tag = " ".join(str(item).split())[:MAX_LEN]
        if tag and tag.lower() not in {x.lower() for x in out}:
            out.append(tag)
        if len(out) >= MAX_TAGS:
            break
    return out


def _file_sig(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def load() -> dict[str, list[str]]:
    path_str = str(FILE)
    sig = _file_sig(FILE)
    if sig is None:
        return {}
    with _lock:
        if _cache["path"] == path_str and _cache["sig"] == sig:
            return {key: list(tags) for key, tags in _cache["data"].items()}
        try:
            raw = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[str]] = {}
    for key, items in raw.items():
        clean = _clean(items)
        if clean:
            out[_key(str(key))] = clean
    with _lock:
        _cache.update(path=path_str, sig=sig, data=out)
    return {key: list(tags) for key, tags in out.items()}


def _save(data: dict[str, list[str]]) -> None:
    with _lock:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        tmp.replace(FILE)
        _cache.update(path=str(FILE), sig=_file_sig(FILE), data={k: list(v) for k, v in data.items()})


def get(key: str) -> list[str]:
    return load().get(_key(key), [])


def set_tags(key: str, items) -> list[str]:
    """Reemplaza las etiquetas automáticas de un modelo. Devuelve las que quedaron."""
    clean = _clean(items)
    data = load()
    k = _key(key)
    if data.get(k) == clean:
        return clean
    if clean:
        data[k] = clean
    else:
        data.pop(k, None)
    _save(data)
    return clean
