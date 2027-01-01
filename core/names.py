"""Nombres de usuario y plataforma que acaban formando rutas de archivo.

El nombre de una grabación es `usuario-Plataforma-fecha` y se usa tal cual como nombre de
archivo y de carpeta. Un usuario con `/`, `\\`, `..` o caracteres de control podría escribir
fuera de la carpeta de grabaciones, así que todo lo que venga de fuera (models.db, la API,
una URL pegada a mano) pasa por aquí antes de llegar al disco.
"""
from __future__ import annotations

import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
PLATFORM_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
_COMPONENT_BAD = re.compile(r"[^A-Za-z0-9_.\-]+")
LOCALE_PREFIXES = frozenset({"es", "en", "fr", "de", "it", "pt", "nl", "ru", "zh", "ja"})


def valid_username(value: str | None) -> bool:
    return bool(USERNAME_RE.match((value or "").strip()))


def url_path_username(parts: list[str]) -> str | None:
    """Usuario de la ruta de una sala, saltando un prefijo de idioma (`/es/usuario`).

    Un segmento suelto que coincida con un idioma (`/es`) se conserva como modelo.
    """
    if not parts:
        return None
    if len(parts) > 1 and parts[0].lower() in LOCALE_PREFIXES:
        return parts[1]
    return parts[0]


def valid_platform(value: str | None) -> bool:
    return bool(PLATFORM_RE.match((value or "").strip()))


def safe_component(value: str, fallback: str = "modelo") -> str:
    """Limpia un nombre para usarlo dentro de una ruta (nunca devuelve vacío ni `.`/`..`).

    Se conserva el resto del nombre tal cual (una grabación de `_user_` sigue llamándose
    `user_...`) pero nunca puede empezar por punto/guion bajo ni contener separadores.
    """
    clean = _COMPONENT_BAD.sub("_", (value or "").strip()).lstrip("._-")
    return clean[:64].rstrip(". ") or fallback
