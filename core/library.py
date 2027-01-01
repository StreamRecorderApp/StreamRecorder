"""Vídeos finales en la carpeta de grabaciones y limpieza automática.

Se consideran .mp4 de la app: los del nombre clásico (`usuario-Plataforma-AAAA-MM-DDTHH_MM_SS...mp4`),
también los antiguos, y los de nombre personalizado que están en el índice oculto de la carpeta,
en la raíz de la carpeta de grabaciones o en una subcarpeta de primer nivel (carpetas por modelo).
Nunca se tocan otros archivos.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import time

from core import filenames


@dataclass
class Video:
    path: Path
    model: str        # 'platform::user' (normalizado como en el nombre del archivo)
    start: float      # epoch de inicio según el nombre o el índice
    size: int
    username: str | None = None
    platform: str | None = None


def _is_temp_name(name: str) -> bool:
    return ".tmp." in name or ".rendering.tmp." in name or ".merging.tmp." in name or ".compressing.tmp." in name


def _video_from_details(path: Path, size: int, details: dict) -> Video:
    return Video(
        path,
        str(details["model"]),
        float(details["start"]),
        size,
        details.get("username"),
        details.get("platform"),
    )


def _video_from_entry(path: Path, size: int, entry: dict | None) -> Video | None:
    if entry:
        model = str(entry.get("model") or "")
        try:
            start = float(entry.get("start"))
        except (TypeError, ValueError):
            start = None
        if "::" in model and start is not None:
            plat_key, _, user_key = model.partition("::")
            return Video(
                path,
                model,
                start,
                size,
                str(entry.get("username") or user_key),
                str(entry.get("platform") or plat_key.capitalize()),
            )
    details = filenames.parse_session_details(path.stem, None)
    if not details:
        return None
    return _video_from_details(path, size, details)


def _relative_to_output(output_dir: Path, file: Path) -> str | None:
    try:
        return file.resolve().relative_to(output_dir.resolve()).as_posix().lower()
    except (ValueError, OSError):
        return None


def library_available(output_dir: Path) -> bool:
    """True si la carpeta de la biblioteca existe y se puede leer.

    False si falta (por ejemplo, unidad desconectada), no es una carpeta o falla su lectura.
    """
    try:
        root = Path(output_dir)
        if not root.is_dir():
            return False
        with os.scandir(root):
            pass
        return True
    except OSError:
        return False


def list_videos(output_dir: Path) -> list[Video]:
    output_dir = Path(output_dir)
    if not output_dir.exists():
        return []
    table = filenames.load_index(output_dir)
    files = list(output_dir.glob("*.mp4")) + list(output_dir.glob("*/*.mp4"))
    videos = []
    for f in files:
        if _is_temp_name(f.name):
            continue
        rel = _relative_to_output(output_dir, f)
        entry = table.get(rel) if rel else None
        if f.name.startswith(".") and entry is None:
            continue
        try:
            if not f.is_file():
                continue
            size = f.stat().st_size
        except OSError:
            continue
        video = _video_from_entry(f, size, entry)
        if video is not None:
            videos.append(video)
    return videos


def protected_paths(temp_dir: Path) -> set[str]:
    """Vídeos pendientes de unir (no se borran aunque cumplan las reglas)."""
    try:
        items = json.loads((temp_dir / ".render_candidates.json").read_text(encoding="utf-8"))
        return {str(Path(c["path"]).resolve()).lower() for c in items}
    except (OSError, ValueError, KeyError):
        return set()


def cleanup_plan(
    output_dir: Path,
    temp_dir: Path,
    max_age_days: float,
    max_gb_per_model: float,
) -> list[tuple[Video, str]]:
    """Devuelve [(vídeo, motivo)] que se borrarían con estas reglas. 0 = regla desactivada."""
    if max_age_days <= 0 and max_gb_per_model <= 0:
        return []
    now = time.time()
    from core import favorites
    protected = protected_paths(temp_dir) | favorites.absolute_set(output_dir)
    videos = [v for v in list_videos(output_dir) if str(v.path.resolve()).lower() not in protected]
    plan: dict[Path, str] = {}

    if max_age_days > 0:
        limit = now - max_age_days * 86400
        for v in videos:
            if v.start < limit:
                plan[v.path] = f"más de {max_age_days:g} días"

    if max_gb_per_model > 0:
        budget = max_gb_per_model * 1024 ** 3
        by_model: dict[str, list[Video]] = {}
        for v in videos:
            if v.path not in plan:
                by_model.setdefault(v.model, []).append(v)
        for model, items in by_model.items():
            items.sort(key=lambda v: v.start, reverse=True)  # se conservan los más recientes
            used = 0
            for v in items:
                used += v.size
                if used > budget:
                    plan[v.path] = f"{model.split('::')[-1]} supera {max_gb_per_model:g} GB"

    by_path = {v.path: v for v in videos}
    return [(by_path[p], reason) for p, reason in plan.items()]


def apply_cleanup(
    plan: list[tuple[Video, str]], output_dir: Path, temp_dir: Path
) -> tuple[int, int]:
    """Borra los vídeos del plan, volviendo a comprobar cada uno justo antes.

    El plan se puede calcular en un hilo y ejecutarse después; entre medias el usuario puede
    marcar un vídeo como favorito, moverlo, sustituirlo o crear un enlace. Nunca se borra nada
    que no siga estando dentro de la carpeta de grabaciones, con el mismo tamaño y las mismas
    reglas que cuando se preparó el plan.
    """
    if not plan:
        return 0, 0
    from core import favorites

    out = output_dir.resolve()
    protected = protected_paths(temp_dir) | favorites.absolute_set(output_dir)
    fresh = {str(v.path.resolve()).lower(): v for v in list_videos(output_dir)}
    deleted, freed = 0, 0
    for v, reason in plan:
        p = v.path
        try:
            rp = p.resolve()
            actual = fresh.get(str(rp).lower())
            if actual is None or actual.size != v.size or actual.model != v.model or actual.start != v.start:
                continue  # el archivo cambió o ya no está donde estaba
            if str(rp).lower() in protected:
                continue  # ahora es favorito o está pendiente de renderizar
            if not rp.is_relative_to(out):
                continue
            if rp.parent != out and rp.parent.parent != out:
                continue  # fuera de la raíz y de las carpetas de primer nivel
            if p.is_symlink() or not p.is_file() or p.suffix.lower() != ".mp4":
                continue
            if p.stat().st_size != v.size:
                continue
            p.unlink()
            filenames.remove_output(output_dir, p)
            deleted += 1
            freed += v.size
            from core import i18n
            print(i18n.tr("[-] Limpieza automática ({reason}): {name}",
                          reason=i18n.tr(reason), name=p.name))
        except OSError as exc:
            from core import i18n
            print(i18n.tr("[!] No se pudo borrar {name}: {exc}", name=p.name, exc=exc))
    return deleted, freed


# ---------------------------------------------------------------- Biblioteca
import hashlib
import subprocess
import threading

_DUR_CACHE: dict[str, float | None] = {}
_DUR_LOCK = threading.Lock()
_DUR_SAVE_LOCK = threading.Lock()
_DUR_DIRTY = False
_DUR_GEN = 0


def _ffprobe_for(ffmpeg_path: str) -> str:
    ff = Path(ffmpeg_path)
    cand = ff.with_name(ff.name.replace("ffmpeg", "ffprobe"))
    return str(cand) if cand.exists() else "ffprobe"


def _normalized_path(path: Path) -> str:
    try:
        resolved = Path(path).resolve()
    except OSError:
        resolved = Path(path)
    return os.path.normcase(str(resolved))


_CACHE_KEY_VERSION = "v2"


def _cache_key(v: Video) -> str:
    # Decision: keys are versioned and built from the normalized absolute path.
    # On the first prune after updating from a build with legacy unversioned keys,
    # _migrate_cache_key converts duration/junk entries and prune_caches renames the
    # matching thumbnail/frame digests in place, so existing caches are kept instead
    # of being silently regenerated. A future key format change must bump
    # _CACHE_KEY_VERSION and provide the same one-time migration; the user-facing
    # note lives in CHANGELOG.md.
    try:
        mtime = v.path.stat().st_mtime
    except OSError:
        mtime = 0
    return f"{_CACHE_KEY_VERSION}:{_normalized_path(v.path)}|{v.size}|{mtime:.0f}"


def _migrate_cache_key(key: str) -> str:
    """Devuelve la clave actual para una clave legada sin versión (ruta sin normalizar)."""
    if not isinstance(key, str) or key.startswith(f"{_CACHE_KEY_VERSION}:"):
        return key
    try:
        old_path, size, mtime = key.rsplit("|", 2)
        int(size)
        int(mtime)
    except (AttributeError, ValueError):
        return key
    return f"{_CACHE_KEY_VERSION}:{_normalized_path(Path(old_path))}|{size}|{mtime}"


def _migrate_cache_dict(data: object) -> tuple[dict, bool]:
    if not isinstance(data, dict):
        return {}, False
    migrated: dict = {}
    changed = False
    for key, value in data.items():
        new_key = _migrate_cache_key(key)
        if new_key != key:
            changed = True
            if new_key in data:
                continue  # ya existe la entrada en el formato actual; se conserva esa
        migrated[new_key] = value
    return migrated, changed


def _cache_file_keys(cache_file: Path) -> set[str]:
    try:
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {k for k in raw if isinstance(k, str)} if isinstance(raw, dict) else set()


def _load_duration_cache_locked(cache_file: Path) -> bool:
    """Carga la caché de duraciones y migra claves legadas; True si hubo migración."""
    global _DUR_DIRTY, _DUR_GEN
    if _DUR_CACHE or not cache_file.exists():
        return False
    try:
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    migrated, changed = _migrate_cache_dict(raw)
    _DUR_CACHE.update(migrated)
    if changed:
        _DUR_DIRTY = True
        _DUR_GEN += 1
    return changed


def video_duration(v: Video, ffmpeg_path: str, cache_file: Path | None = None) -> float | None:
    key = _cache_key(v)
    with _DUR_LOCK:
        if cache_file:
            _load_duration_cache_locked(cache_file)
        if key in _DUR_CACHE:
            return _DUR_CACHE[key]
    try:
        res = subprocess.run(
            [_ffprobe_for(ffmpeg_path), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(v.path)],
            capture_output=True, text=True, timeout=30,
        )
        dur = float(res.stdout.strip()) if res.returncode == 0 and res.stdout.strip() else None
    except Exception:
        dur = None
    global _DUR_DIRTY, _DUR_GEN
    with _DUR_LOCK:
        _DUR_CACHE[key] = dur
        _DUR_DIRTY = True
        _DUR_GEN += 1
    return dur


def duration_cache_dirty() -> bool:
    with _DUR_LOCK:
        return _DUR_DIRTY


def save_duration_cache(cache_file: Path) -> None:
    global _DUR_DIRTY
    with _DUR_SAVE_LOCK:
        with _DUR_LOCK:
            data = dict(_DUR_CACHE)
            gen = _DUR_GEN
        tmp = cache_file.with_name(f".{cache_file.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, cache_file)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass
            return  # keep dirty so the write is retried later
        with _DUR_LOCK:
            if _DUR_GEN == gen:
                _DUR_DIRTY = False


def thumb_path(v: Video, thumbs_dir: Path) -> Path:
    digest = hashlib.sha1(_cache_key(v).encode("utf-8")).hexdigest()[:16]
    return thumbs_dir / f"{digest}.jpg"


def make_thumb(v: Video, ffmpeg_path: str, thumbs_dir: Path, duration: float | None) -> Path | None:
    out = thumb_path(v, thumbs_dir)
    if out.exists() and out.stat().st_size > 0:
        return out
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    at = max(1.0, (duration or 30) * 0.15)
    try:
        subprocess.run(
            [ffmpeg_path, "-y", "-v", "error", "-ss", f"{at:.1f}", "-i", str(v.path), "-frames:v", "1",
             "-vf", "scale=320:-2", "-q:v", "5", str(out)],
            capture_output=True, timeout=30,
        )
    except Exception:
        return None
    return out if out.exists() and out.stat().st_size > 0 else None


def video_at(output_dir: Path, path: Path, index: dict[str, dict] | None = None) -> Video | None:
    """Metadatos de un vídeo final concreto (índice de nombres personalizados o nombre clásico)."""
    output_dir = Path(output_dir)
    p = Path(path)
    try:
        if p.suffix.lower() != ".mp4" or _is_temp_name(p.name) or not p.is_file():
            return None
        if not p.resolve().is_relative_to(output_dir.resolve()):
            return None
        size = p.stat().st_size
    except OSError:
        return None
    entry = filenames.lookup_output(output_dir, p, index)
    return _video_from_entry(p, size, entry)


def resolve_library_video(output_dir: Path, rel: str,
                          index: dict[str, dict] | None = None) -> Video | None:
    """Vídeo de la biblioteca a partir de la ruta relativa que manda el panel (o None)."""
    try:
        base = Path(output_dir).resolve()
        p = (Path(output_dir) / rel).resolve()
        p.relative_to(base)
    except (ValueError, OSError):
        return None
    return video_at(output_dir, p, index)


def resolve_library_path(output_dir: Path, rel: str) -> Path | None:
    """Convierte la ruta relativa que manda el panel en una ruta segura de un vídeo de la app."""
    v = resolve_library_video(output_dir, rel)
    return v.path if v is not None else None


def frame_path(v: Video, frames_dir: Path, at: float) -> Path:
    digest = hashlib.sha1(_cache_key(v).encode("utf-8")).hexdigest()[:16]
    return frames_dir / f"{digest}_{int(max(0.0, at))}.jpg"


def make_frame(v: Video, ffmpeg_path: str, frames_dir: Path, at: float) -> Path | None:
    """Un fotograma en el segundo `at`, para la miniatura al pasar el ratón por la línea de tiempo."""
    out = frame_path(v, frames_dir, at)
    if out.exists() and out.stat().st_size > 0:
        return out
    frames_dir.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [ffmpeg_path, "-y", "-v", "error", "-ss", f"{max(0.0, at):.1f}", "-i", str(v.path),
             "-frames:v", "1", "-vf", "scale=320:-2", "-q:v", "6", str(out)],
            capture_output=True, timeout=20,
        )
    except Exception:
        return None
    return out if out.exists() and out.stat().st_size > 0 else None


def preview_path(v: Video, thumbs_dir: Path) -> Path:
    digest = hashlib.sha1(_cache_key(v).encode("utf-8")).hexdigest()[:16]
    return thumbs_dir / f"{digest}_strip.jpg"


def make_preview(v: Video, ffmpeg_path: str, thumbs_dir: Path, duration: float | None, frames: int = 10) -> Path | None:
    """Tira de `frames` fotogramas repartidos por el vídeo (vista previa al pasar el ratón)."""
    out = preview_path(v, thumbs_dir)
    if out.exists() and out.stat().st_size > 0:
        return out
    if not duration or duration < 10:
        return None
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_path, "-y", "-v", "error"]
    for i in range(frames):
        cmd += ["-ss", f"{duration * (i + 0.5) / frames:.2f}", "-i", str(v.path)]
    chains = [
        f"[{i}:v]scale=320:180:force_original_aspect_ratio=decrease,"
        f"pad=320:180:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuvj420p[f{i}]"
        for i in range(frames)
    ]
    graph = ";".join(chains) + ";" + "".join(f"[f{i}]" for i in range(frames)) + f"hstack=inputs={frames}[out]"
    tmp = out.with_name(out.stem + ".part.jpg")
    cmd += ["-filter_complex", graph, "-map", "[out]", "-frames:v", "1", "-q:v", "6", str(tmp)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=90)
        if tmp.exists() and tmp.stat().st_size > 0:
            tmp.replace(out)
            return out
    except Exception:
        pass
    tmp.unlink(missing_ok=True)
    return None


def model_stats(videos: list[Video], durations: dict) -> dict[str, dict]:
    """Agrega por modelo: nº de vídeos, bytes, segundos, primera/última grabación y
    segundos grabados por hora del día (24) y día de la semana (7, lunes=0)."""
    from datetime import datetime, timedelta

    stats: dict[str, dict] = {}
    for v in videos:
        s = stats.setdefault(v.model, {
            "count": 0, "bytes": 0, "seconds": 0.0, "first": v.start, "last": v.start,
            "hours": [0.0] * 24, "weekdays": [0.0] * 7,
        })
        d = durations.get(v.path) or 0.0
        s["count"] += 1
        s["bytes"] += v.size
        s["seconds"] += d
        s["first"] = min(s["first"], v.start)
        s["last"] = max(s["last"], v.start)
        # Reparte la duración entre las horas que abarca la grabación
        t = datetime.fromtimestamp(v.start)
        end = t + timedelta(seconds=d)
        while t < end:
            nxt = min(end, t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
            secs = (nxt - t).total_seconds()
            s["hours"][t.hour] += secs
            s["weekdays"][t.weekday()] += secs
            t = nxt
    return stats


# ---------------------------------------------------------------- vídeos basura
_JUNK_CACHE: dict[str, list[str]] = {}
_JUNK_LOCK = threading.Lock()
JUNK_SHORT_SECONDS = 60


def _junk_cache_load(cache_file: Path | None) -> bool:
    """Carga la caché de basura y migra claves legadas; True si hubo migración."""
    if _JUNK_CACHE or not cache_file or not cache_file.exists():
        return False
    try:
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    migrated, changed = _migrate_cache_dict(raw)
    _JUNK_CACHE.update(migrated)
    return changed


def save_junk_cache(cache_file: Path) -> None:
    with _JUNK_LOCK:
        data = dict(_JUNK_CACHE)
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def _has_audio(path: Path, ffmpeg_path: str) -> bool | None:
    try:
        res = subprocess.run(
            [_ffprobe_for(ffmpeg_path), "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=30,
        )
    except Exception:
        return None
    if res.returncode != 0:
        return None
    return bool(res.stdout.strip())


def _mostly_black(path: Path, ffmpeg_path: str, duration: float, samples: int = 5) -> bool | None:
    """Mira `samples` fotogramas repartidos (reducidos a 16x9 en gris): True si todos son casi negros."""
    cmd = [ffmpeg_path, "-v", "error"]
    for i in range(samples):
        cmd += ["-ss", f"{duration * (i + 0.5) / samples:.2f}", "-i", str(path)]
    chains = ";".join(f"[{i}:v]scale=16:9,format=gray,setsar=1[f{i}]" for i in range(samples))
    graph = chains + ";" + "".join(f"[f{i}]" for i in range(samples)) + f"vstack=inputs={samples}[out]"
    cmd += ["-filter_complex", graph, "-map", "[out]", "-frames:v", "1", "-f", "rawvideo", "-"]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=60)
    except Exception:
        return None
    px = res.stdout
    if res.returncode != 0 or len(px) < 16 * 9 * samples:
        return None
    frame = 16 * 9
    for i in range(samples):
        f = px[i * frame:(i + 1) * frame]
        if sum(f) / frame > 22 or max(f) > 60:
            return False
    return True


def junk_cached(v: Video, cache_file: Path | None = None) -> list[str] | None:
    """Motivos ya cacheados para un vídeo (None si aún hay que analizarlo)."""
    key = _cache_key(v)
    with _JUNK_LOCK:
        migrated = _junk_cache_load(cache_file)
        result = list(_JUNK_CACHE[key]) if key in _JUNK_CACHE else None
    if migrated and cache_file:
        save_junk_cache(cache_file)
    return result


def junk_reasons(v: Video, ffmpeg_path: str, duration: float | None, cache_file: Path | None = None) -> list[str]:
    """Motivos por los que un vídeo parece inservible (vacío = está bien). Se guarda en caché."""
    key = _cache_key(v)
    cached_reasons = junk_cached(v, cache_file)
    if cached_reasons is not None:
        return cached_reasons
    reasons: list[str] = []
    if duration is None:
        reasons.append("No se puede leer (puede estar dañado)")
    else:
        if duration < JUNK_SHORT_SECONDS:
            reasons.append("Dura menos de 1 minuto")
        if _has_audio(v.path, ffmpeg_path) is False:
            reasons.append("Sin sonido")
        if duration >= 2 and _mostly_black(v.path, ffmpeg_path, duration):
            reasons.append("Imagen casi negra")
    with _JUNK_LOCK:
        _JUNK_CACHE[key] = reasons
    return reasons


_LAST_PRUNE: dict[str, float] = {}
_LAST_PRUNE_LOCK = threading.Lock()
PRUNE_INTERVAL_SECONDS = 3600.0


def prune_caches(videos: list[Video], temp_dir: Path, *, force: bool = False,
                 output_dir: Path | None = None) -> bool:
    """Quita de las cachés de duración/basura/miniaturas/fotogramas lo que ya no corresponde
    a ningún vídeo de la biblioteca (vídeos borrados, renombrados o modificados).

    Si se indica `output_dir` y la biblioteca no está disponible (carpeta ausente,
    unidad desconectada o sin permisos), no se poda nada y se devuelve False. Una
    biblioteca accesible pero vacía sí poda sus cachés huérfanas.
    """
    if output_dir is not None and not library_available(output_dir):
        return False
    temp_root = Path(temp_dir)
    cache_id = str(temp_root)
    now = time.monotonic()
    with _LAST_PRUNE_LOCK:
        last_prune = _LAST_PRUNE.get(cache_id)
        if not force and last_prune is not None and now - last_prune < PRUNE_INTERVAL_SECONDS:
            return False
        _LAST_PRUNE[cache_id] = now

    valid_by_video = [(v, _cache_key(v)) for v in videos]
    valid_keys = {key for _, key in valid_by_video}
    durations_file = temp_root / ".library_durations.json"
    junk_file = temp_root / ".library_junk.json"

    # Legacy (unversioned) keys may still name existing videos: map their digests to
    # the current keys before pruning so thumbnails/frames are renamed, not deleted.
    legacy_keys = _cache_file_keys(durations_file) | _cache_file_keys(junk_file)
    for v, _ in valid_by_video:
        try:
            mtime = v.path.stat().st_mtime
        except OSError:
            mtime = 0
        legacy_keys.add(f"{v.path}|{v.size}|{mtime:.0f}")
        try:
            legacy_keys.add(f"{Path(v.path).resolve()}|{v.size}|{mtime:.0f}")
        except OSError:
            pass
    digest_moves: dict[str, str] = {}
    for old_key in legacy_keys:
        new_key = _migrate_cache_key(old_key)
        if new_key == old_key or new_key not in valid_keys:
            continue
        old_digest = hashlib.sha1(old_key.encode("utf-8")).hexdigest()[:16]
        new_digest = hashlib.sha1(new_key.encode("utf-8")).hexdigest()[:16]
        if old_digest != new_digest:
            digest_moves[old_digest] = new_digest

    global _DUR_DIRTY, _DUR_GEN
    with _DUR_LOCK:
        migrated_durations = _load_duration_cache_locked(durations_file)
        removed = 0
        for key in list(_DUR_CACHE):
            if key not in valid_keys:
                _DUR_CACHE.pop(key, None)
                removed += 1
        if removed:
            _DUR_DIRTY = True
            _DUR_GEN += 1
    if migrated_durations or removed:
        save_duration_cache(durations_file)

    with _JUNK_LOCK:
        migrated_junk = _junk_cache_load(junk_file)
        removed_junk = 0
        for key in list(_JUNK_CACHE):
            if key not in valid_keys:
                _JUNK_CACHE.pop(key, None)
                removed_junk += 1
    if migrated_junk or removed_junk:
        save_junk_cache(junk_file)

    valid_digests = {hashlib.sha1(key.encode("utf-8")).hexdigest()[:16] for key in valid_keys}
    import re
    for folder, pattern in (
        (temp_root / ".libthumbs", re.compile(r"^([0-9a-f]{16})(?:_strip)?\.jpg$")),
        (temp_root / ".libframes", re.compile(r"^([0-9a-f]{16})_\d+\.jpg$")),
    ):
        if not folder.is_dir():
            continue
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    match = pattern.match(entry.name)
                    if not match:
                        continue
                    digest = match.group(1)
                    moved_digest = digest_moves.get(digest)
                    if moved_digest:
                        target = folder / (moved_digest + entry.name[len(digest):])
                        if not target.exists():
                            try:
                                if entry.is_file():
                                    os.replace(entry.path, target)
                                    continue
                            except OSError:
                                pass
                    if digest in valid_digests:
                        continue
                    try:
                        if entry.is_file():
                            Path(entry.path).unlink()
                    except OSError:
                        pass
        except OSError:
            pass
    return True