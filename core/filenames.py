"""Nombres de archivo configurables y metadatos de los vídeos finales.

El nombre interno de una sesión (`usuario-Plataforma-fecha`) se mantiene para la carpeta
temporal, la cola de render, la unión de cortes y la recuperación. El nombre del vídeo final
sale de la plantilla `filename_template` (Ajustes → Vídeo final) y se guarda en un índice
oculto junto a los vídeos para que la Biblioteca, la limpieza, la búsqueda y el resto de
funciones sigan conociendo el modelo y la hora de inicio aunque el nombre sea personalizado.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import tempfile
import threading

from core.names import safe_component

DEFAULT_FILENAME_TEMPLATE = "{model_username}-{platform}-{DateTime}"
EXTENSION = ".mp4"
INDEX_FILENAME = ".streamrecorder_index.json"

SESSION_NAME_RE = re.compile(
    r"^(?P<user>.+)-(?P<plat>[A-Za-z]+)-(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}_\d{2}_\d{2})"
)

# Caracteres que no valen en un nombre de archivo de Windows (además de los de control).
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *{f"COM{i}" for i in range(1, 10)},
    *{f"LPT{i}" for i in range(1, 10)},
}
_MAX_STEM = 120

_INDEX_LOCK = threading.RLock()


def _tz_and_label(settings: dict | None) -> tuple[timezone, str]:
    st = settings or {}
    try:
        hours = float(st.get("timezone_offset_hours", 1))
    except (TypeError, ValueError):
        hours = 1.0
    tz = timezone(timedelta(hours=hours))
    label = str(st.get("timezone_label", "+01_00"))
    return tz, label


def _as_datetime(start_dt: datetime | None, settings: dict | None) -> tuple[datetime, str]:
    tz, label = _tz_and_label(settings)
    if start_dt is None:
        dt = datetime.now(tz)
    else:
        dt = start_dt.astimezone(tz) if start_dt.tzinfo is not None else start_dt.replace(tzinfo=tz)
    return dt, label


def sanitize_filename_stem(value: str) -> str:
    """Limpia solo lo que Windows no admite en un nombre de archivo.

    El resto de caracteres escritos por el usuario (_, [, ], -, espacios, etc.) se
    conservan tal cual. Nunca devuelve vacío ni un nombre reservado de Windows.
    """
    text = _INVALID_FILENAME_CHARS.sub("_", str(value or ""))
    # Un punto o espacio final no es válido en Windows; se quita solo al final.
    text = text.rstrip(" .")
    if len(text) > _MAX_STEM:
        text = text[:_MAX_STEM].rstrip(" .")
    if not text:
        return "video"
    base = text.split(".", 1)[0].strip().upper()
    if base in _WINDOWS_RESERVED:
        text = "_" + text
    return text


def format_filename(
    template: str | None,
    username: str,
    platform: str,
    start_dt: datetime | None = None,
    settings: dict | None = None,
) -> str:
    """Nombre final `.mp4` a partir de la plantilla y los datos de la sesión.

    Marcadores: `{model_username}`, `{Platform}` (mayúsculas), `{platform}` (tal cual),
    `{DateTime}`, `{Date}` y `{Time}`. Lo que no sea un marcador conocido se conserva
    literalmente; solo los caracteres inválidos en Windows se sustituyen por `_`.
    """
    dt, tz_label = _as_datetime(start_dt, settings)
    raw_template = str(template if template is not None else DEFAULT_FILENAME_TEMPLATE)
    if not raw_template.strip():
        raw_template = DEFAULT_FILENAME_TEMPLATE
    clean_user = safe_component(username, "modelo")
    clean_platform = safe_component(platform, "plataforma")
    replacements = {
        "{model_username}": clean_user,
        "{Platform}": clean_platform.upper(),
        "{platform}": clean_platform,
        "{DateTime}": dt.strftime("%Y-%m-%dT%H_%M_%S") + tz_label,
        "{Date}": dt.strftime("%Y-%m-%d"),
        "{Time}": dt.strftime("%H_%M_%S"),
    }
    text = raw_template
    for token, value in replacements.items():
        text = text.replace(token, value)
    text = text.strip()
    # Si el usuario ya escribió .mp4 al final, no se duplica.
    if text.lower().endswith(EXTENSION):
        text = text[: -len(EXTENSION)]
    stem = sanitize_filename_stem(text)
    return stem + EXTENSION


def preview_filename(
    template: str | None,
    settings: dict | None = None,
    username: str = "model1294",
    platform: str = "Stripchat",
    start_dt: datetime | None = None,
) -> str:
    """Vista previa para Ajustes con un usuario y una plataforma de ejemplo."""
    return format_filename(template, username, platform, start_dt, settings)


_TAIL_OFFSET_RE = re.compile(r"^(?P<sign>[+-])(?P<hh>\d{2})_(?P<mm>\d{2})")


def _tail_timezone(tail: str) -> timezone | None:
    """Desfase explícito del sufijo del nombre (`+01_00`, `-03_00`...), si lo lleva."""
    m = _TAIL_OFFSET_RE.match(str(tail or ""))
    if not m:
        return None
    hours, minutes = int(m.group("hh")), int(m.group("mm"))
    if hours > 14 or minutes > 59:
        return None
    delta = timedelta(hours=hours, minutes=minutes)
    if m.group("sign") == "-":
        delta = -delta
    return timezone(delta)


def parse_session_details(session_name: str, settings: dict | None = None) -> dict | None:
    """Descompone un nombre interno de sesión en usuario, plataforma y hora de inicio."""
    raw = str(session_name or "")
    stem = Path(raw).stem if raw.lower().endswith(EXTENSION) else raw
    m = SESSION_NAME_RE.match(stem)
    if not m:
        return None
    try:
        naive = datetime.strptime(m.group("ts"), "%Y-%m-%dT%H_%M_%S")
    except ValueError:
        return None
    username = m.group("user")
    platform = m.group("plat")
    # El desfase incrustado en el nombre manda: puede no coincidir con la zona del sistema
    # ni con los ajustes actuales (issue #19: los vídeos empezaban a contar una hora tarde).
    tz = _tail_timezone(stem[m.end():])
    if tz is None and settings is not None:
        tz, _ = _tz_and_label(settings)
    if tz is not None:
        dt = naive.replace(tzinfo=tz)
        start = dt.timestamp()
    else:
        dt = naive
        start = naive.timestamp()
    return {
        "username": username,
        "platform": platform,
        "model": f"{platform.lower()}::{username.lower()}",
        "start": float(start),
        "dt": dt,
        "stem": stem,
    }


def format_filename_for_session(
    template: str | None,
    session_name: str,
    settings: dict | None = None,
) -> str | None:
    """Nombre final calculado a partir del nombre interno de sesión."""
    details = parse_session_details(session_name, settings)
    if not details:
        return None
    return format_filename(
        template,
        details["username"],
        details["platform"],
        details["dt"],
        settings,
    )


# ---------------------------------------------------------------- índice de vídeos finales
def _index_path(output_dir: Path) -> Path:
    return Path(output_dir) / INDEX_FILENAME


def _read_index_unlocked(output_dir: Path) -> dict[str, dict]:
    try:
        raw = json.loads(_index_path(output_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    files = raw.get("files") if isinstance(raw, dict) else None
    if not isinstance(files, dict):
        return {}
    out: dict[str, dict] = {}
    for key, entry in files.items():
        if isinstance(key, str) and isinstance(entry, dict):
            out[key.lower()] = entry
    return out


def load_index(output_dir: Path) -> dict[str, dict]:
    """Índice de vídeos finales: {ruta relativa en minúsculas: metadatos}."""
    with _INDEX_LOCK:
        return _read_index_unlocked(Path(output_dir))


def _write_index_unlocked(output_dir: Path, files: dict[str, dict]) -> None:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    doc = {"version": 1, "files": files}
    fd, tmp_name = tempfile.mkstemp(prefix=".streamrecorder_index.", suffix=".tmp", dir=str(out))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, _index_path(out))
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _relative_key(output_dir: Path, file: Path) -> tuple[str, str] | None:
    try:
        base = Path(output_dir).resolve()
        rel = Path(file).resolve().relative_to(base).as_posix()
    except (ValueError, OSError):
        return None
    return rel, rel.lower()


def lookup_output(output_dir: Path, file: Path, files: dict[str, dict] | None = None) -> dict | None:
    key = _relative_key(output_dir, file)
    if not key:
        return None
    table = load_index(output_dir) if files is None else files
    return table.get(key[1])


def register_output(
    output_dir: Path,
    file: Path,
    *,
    model: str,
    start: float,
    username: str | None = None,
    platform: str | None = None,
    session: str | None = None,
    kind: str = "render",
) -> None:
    """Guarda quién es el vídeo y cuándo empezó para un archivo final."""
    key = _relative_key(output_dir, file)
    if not key:
        return
    rel, rel_lower = key
    plat_key, _, user_key = str(model or "").partition("::")
    plat_key, user_key = plat_key.lower(), user_key.lower()
    if not username or not platform:
        details = parse_session_details(session or "", None) if session else None
        if details:
            username = username or details["username"]
            platform = platform or details["platform"]
    entry: dict = {
        "path": rel,
        "model": f"{plat_key}::{user_key}",
        "start": float(start),
        "username": username or user_key,
        "platform": platform or (plat_key[:1].upper() + plat_key[1:] if plat_key else ""),
        "kind": str(kind or "render"),
    }
    if session:
        entry["session"] = str(session)
    with _INDEX_LOCK:
        files = _read_index_unlocked(Path(output_dir))
        files[rel_lower] = entry
        _write_index_unlocked(Path(output_dir), files)


def register_output_for_session(
    output_dir: Path,
    file: Path,
    session: str,
    settings: dict | None = None,
    *,
    kind: str = "render",
) -> dict | None:
    """Registra `file` usando el nombre interno de sesión como fuente de metadatos."""
    details = parse_session_details(session, settings)
    if not details:
        return None
    register_output(
        output_dir,
        file,
        model=details["model"],
        start=details["start"],
        username=details["username"],
        platform=details["platform"],
        session=session,
        kind=kind,
    )
    return details


def remove_output(output_dir: Path, file: Path) -> None:
    key = _relative_key(output_dir, file)
    if not key:
        return
    with _INDEX_LOCK:
        files = _read_index_unlocked(Path(output_dir))
        if key[1] in files:
            files.pop(key[1], None)
            _write_index_unlocked(Path(output_dir), files)


def remove_outputs(output_dir: Path, files_to_remove: list[Path]) -> None:
    keys = [k[1] for f in files_to_remove if (k := _relative_key(output_dir, f))]
    if not keys:
        return
    with _INDEX_LOCK:
        files = _read_index_unlocked(Path(output_dir))
        changed = False
        for key in keys:
            if key in files:
                files.pop(key, None)
                changed = True
        if changed:
            _write_index_unlocked(Path(output_dir), files)


def find_session_output(output_dir: Path, session: str) -> Path | None:
    """Ruta final ya existente de una sesión (aunque el nombre sea personalizado)."""
    if not session:
        return None
    table = load_index(output_dir)
    out = Path(output_dir)
    for entry in table.values():
        if entry.get("session") != session:
            continue
        rel = str(entry.get("path") or "")
        if not rel:
            continue
        cand = out / rel
        try:
            if cand.is_file() and cand.stat().st_size > 0:
                return cand
        except OSError:
            continue
    return None
