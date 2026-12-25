# core/post_action.py
"""Acción al terminar: ejecuta un comando propio cuando un vídeo final está listo.

El comando sale de los ajustes (`post_action_command`) y admite marcadores:
`{path}` (archivo), `{dir}` (carpeta), `{name}` (nombre sin extensión),
`{model}` y `{platform}` (sacados del nombre de sesión). Se lanza en segundo
plano, con la salida en un registro, para no retrasar la unión de vídeos.
"""
from datetime import datetime
from pathlib import Path
import subprocess
import sys

from core import i18n
from core.postprocess import parse_session_name


def build_command(template: str, path: Path, name: str,
                  model: str = "", platform: str = "") -> str | None:
    """Comando con los marcadores sustituidos, o None si la plantilla está vacía.

    `model` y `platform` pueden venir ya resueltos (vídeos con nombre personalizado);
    si no, se sacan del nombre de sesión clásico.
    """
    template = str(template or "").strip()
    if not template:
        return None
    parsed = parse_session_name(name)
    key = parsed[0] if parsed else ""
    plat_key, _, model_key = key.partition("::")
    if not platform:
        platform = plat_key
    if not model:
        model = model_key
    return (template
            .replace("{path}", str(path))
            .replace("{dir}", str(path.parent))
            .replace("{name}", name)
            .replace("{model}", model)
            .replace("{platform}", platform))


def run(template: str, path: Path, name: str, log_dir: Path,
        model: str = "", platform: str = "") -> subprocess.Popen | None:
    """Lanza el comando (sin esperar). Devuelve el proceso o None si no hay nada que hacer."""
    command = build_command(template, path, name, model, platform)
    if not command or not path.exists():
        return None
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "post_action.log"
        log = open(log_path, "a", encoding="utf-8", errors="replace")
        log.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} {command}\n")
        log.flush()
        if sys.platform == "win32":
            args = ["cmd", "/c", command]
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        else:
            args = ["/bin/sh", "-c", command]
            flags = 0
        proc = subprocess.Popen(  # noqa: S603 - es un comando que escribe el propio usuario
            args, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            creationflags=flags, start_new_session=(sys.platform != "win32"),
        )
        print(i18n.tr("[i] Acción al terminar lanzada para {name}", name=name))
        return proc
    except OSError as exc:
        print(i18n.tr("[!] Acción al terminar: no se pudo ejecutar «{command}» ({exc})",
                      command=command, exc=exc))
        return None
