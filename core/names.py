"""Nombres de usuario y plataforma que acaban formando rutas de archivo.

El nombre de una grabación es `usuario-Plataforma-fecha` y se usa tal cual como nombre de
archivo y de carpeta. Un usuario con `/`, `\\`, `..` o caracteres de control podría escribir
fuera de la carpeta de grabaciones, así que todo lo que venga de fuera (models.yaml, la API,
una URL pegada a mano) pasa por aquí antes de llegar al disco.
"""
from __future__ import annotations

import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
PLATFORM_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
_COMPONENT_BAD = re.compile(r"[^A-Za-z0-9_.\-]+")


def valid_username(value: str | None) -> bool:
    return bool(USERNAME_RE.match((value or "").strip()))


def valid_platform(value: str | None) -> bool:
    return bool(PLATFORM_RE.match((value or "").strip()))


def safe_component(value: str, fallback: str = "modelo") -> str:
    """Limpia un nombre para usarlo dentro de una ruta (nunca devuelve vacío ni `.`/`..`).

    Se conserva el resto del nombre tal cual (una grabación de `_user_` sigue llamándose
    `user_...`) pero nunca puede empezar por punto/guion bajo ni contener separadores.
    """
    clean = _COMPONENT_BAD.sub("_", (value or "").strip()).lstrip("._-")
    return clean[:64].rstrip(". ") or fallback
