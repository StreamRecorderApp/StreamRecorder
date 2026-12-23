"""Listas de reproducción de la Biblioteca.

Se guardan en playlists.json (carpeta de datos) como [{"name": ..., "items": [ruta relativa, ...]}],
con las rutas relativas a la carpeta de grabaciones y en el orden en que se reproducen.
Si un vídeo se borra, simplemente deja de aparecer (se limpia al leer la lista desde el panel).
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from core.i18n import tr

FILE = Path("playlists.json")
_lock = threading.Lock()
MAX_NAME = 60


def _norm(rel: str) -> str:
    return rel.replace("\\", "/").strip("/")


def load() -> list[dict]:
    with _lock:
        try:
            data = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    out = []
    for pl in data if isinstance(data, list) else []:
        if isinstance(pl, dict) and isinstance(pl.get("name"), str):
            out.append({"name": pl["name"], "items": [_norm(str(p)) for p in pl.get("items", []) if p]})
    return out


def _save(lists: list[dict]) -> None:
    with _lock:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(lists, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(FILE)


def _find(lists: list[dict], name: str) -> dict | None:
    k = name.strip().lower()
    return next((pl for pl in lists if pl["name"].lower() == k), None)


def apply(action: str, name: str, items: list[str] | None = None, new_name: str = "",
          index: int = 0, delta: int = 0) -> tuple[bool, str]:
    """Aplica un cambio. Devuelve (ok, mensaje)."""
    name = name.strip()[:MAX_NAME]
    items = [_norm(p) for p in (items or []) if p]
    lists = load()
    pl = _find(lists, name) if name else None

    if action == "create":
        if not name:
            return False, tr("Escribe un nombre para la lista.")
        if pl:
            return False, tr("Ya hay una lista «{name}».", name=pl["name"])
        lists.append({"name": name, "items": list(dict.fromkeys(items))})
        _save(lists)
        return True, tr("Lista «{name}» creada", name=name) + (tr(" con {n} vídeo(s).", n=len(items)) if items else ".")
    if pl is None:
        return False, tr("Esa lista ya no existe.")
    if action == "delete":
        lists.remove(pl)
        _save(lists)
        return True, tr("Lista «{name}» borrada (los vídeos no se tocan).", name=pl["name"])
    if action == "rename":
        new_name = new_name.strip()[:MAX_NAME]
        if not new_name:
            return False, tr("Escribe el nuevo nombre.")
        other = _find(lists, new_name)
        if other and other is not pl:
            return False, tr("Ya hay una lista «{name}».", name=other["name"])
        pl["name"] = new_name
        _save(lists)
        return True, tr("Lista renombrada a «{new_name}».", new_name=new_name)
    if action == "add":
        have = {p.lower() for p in pl["items"]}
        new = [p for p in dict.fromkeys(items) if p.lower() not in have]
        pl["items"] += new
        _save(lists)
        skipped = len(items) - len(new)
        return True, tr("Añadido(s) {n} a «{name}»", n=len(new), name=pl["name"]) + (tr(" ({skipped} ya estaban).", skipped=skipped) if skipped else ".")
    if action == "remove":
        drop = {p.lower() for p in items}
        before = len(pl["items"])
        pl["items"] = [p for p in pl["items"] if p.lower() not in drop]
        _save(lists)
        return True, tr("Quitado(s) {n} de «{name}».", n=before - len(pl["items"]), name=pl["name"])
    if action == "move":
        it = pl["items"]
        if not (0 <= index < len(it)):
            return False, tr("Posición no válida.")
        j = max(0, min(len(it) - 1, index + delta))
        it.insert(j, it.pop(index))
        _save(lists)
        return True, ""
    return False, tr("Acción desconocida.")
