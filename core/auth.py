"""Token de proceso del motor.

La API escucha en 127.0.0.1, pero eso no la protege de las páginas web abiertas en el navegador
ni de otros programas locales. Cada motor genera un token aleatorio, lo guarda en
`.engine_token` dentro de la carpeta de datos (la app lo lee de ahí) y lo exige en todas las
peticiones salvo las públicas (el panel, `/api/ping` y los proxies del visor, que ya llevan su
propio token de capacidad).

Se acepta en la cabecera `X-SR-Token`, en `?token=` (para `<img>`, `<video>` y EventSource, que no
pueden mandar cabeceras) o en la cookie `sr_token` (el panel web, que es del mismo origen).
"""
from __future__ import annotations

import os
from pathlib import Path
import secrets

TOKEN_FILENAME = ".engine_token"
_COOKIE = "sr_token"
_MIN_LEN = 32

_TOKEN: str = ""


def token_file(config_mgr) -> Path:
    try:
        base = Path(config_mgr.config_path).resolve().parent
    except Exception:
        base = Path.cwd()
    return base / TOKEN_FILENAME


def load_or_create(config_mgr) -> str:
    """Devuelve el token del motor, creándolo la primera vez.

    `SR_ENGINE_TOKEN` manda si está definido: en Docker es más cómodo fijar la clave desde
    el entorno (docker-compose) que leerla de un archivo dentro del volumen.
    """
    global _TOKEN
    if _TOKEN:
        return _TOKEN
    env = os.environ.get("SR_ENGINE_TOKEN", "").strip()
    if env:
        if len(env) >= _MIN_LEN:
            _TOKEN = env
            return _TOKEN
        from core import i18n
        print(i18n.tr("[!] SR_ENGINE_TOKEN es demasiado corto (mínimo {n} caracteres); se usa el token guardado.",
                      n=_MIN_LEN))
    path = token_file(config_mgr)
    try:
        tok = path.read_text(encoding="utf-8").strip()
    except OSError:
        tok = ""
    if len(tok) < _MIN_LEN:
        tok = secrets.token_urlsafe(32)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                path.write_text(tok, encoding="utf-8")
            else:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                try:
                    os.fchmod(fd, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        fd = -1
                        handle.write(tok)
                finally:
                    if fd >= 0:
                        os.close(fd)
        except OSError as exc:
            from core import i18n
            print(i18n.tr("[!] No se pudo guardar el token del motor en {path}: {exc}",
                          path=path, exc=exc))
    _TOKEN = tok
    return tok


def current() -> str:
    return _TOKEN


def matches(value: str | None) -> bool:
    tok = _TOKEN
    if not tok or not value:
        return False
    return secrets.compare_digest(tok, value)


def from_request(request) -> str:
    return (
        request.headers.get("X-SR-Token")
        or request.query.get("token")
        or request.cookies.get(_COOKIE)
        or ""
    )


def cookie_name() -> str:
    return _COOKIE
