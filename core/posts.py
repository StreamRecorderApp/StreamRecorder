"""Descarga automática de posts públicos (fotos y vídeos) y foto de perfil.

Solo usa contenido público y gratuito que la plataforma muestra sin iniciar sesión:
- Chaturbate: conjuntos públicos de fotos/vídeos del perfil (`photo_sets` sin tokens ni club).
- Stripchat: álbumes y vídeos públicos gratuitos y la foto de perfil original.
- AmateurTV: foto de perfil pública (no expone álbumes/posts públicos en su API).
Se ignoran los modelos pausados y los que quedan fuera del modo solo. El estado de lo ya
descargado se guarda aparte para no volver a bajarlo aunque el archivo se haya borrado.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from typing import Any
from urllib.parse import quote, urlparse

from core import filenames, i18n, models_store, profiles
from core.atomic_io import replace_with_retry
from core.url_safety import (
    MAX_MANIFEST_BYTES, FetchedText, UnsafeRemoteUrl, is_hls_playlist,
    local_validated_playlist_url, loopback_bypass_proxy_env, looks_like_mpd,
    read_limited_response, resolve_validated_hls_playlist, response_final_url,
    rewrite_hls_playlist_urls, safe_aiohttp_get, safe_browser_get, safe_remote_url,
)
from platforms.base import RateLimited, _HostThrottle
from core.names import safe_component

STATE_FILE = Path(".posts_state.json")
PLATFORM_ALIASES = {"amateur": "amateurtv", "es.amateur": "amateurtv"}
PLATFORM_NAMES = {
    "chaturbate": "Chaturbate",
    "stripchat": "Stripchat",
    "amateurtv": "AmateurTV",
    "camsoda": "CamSoda",
}
SCAN_INTERVAL_SECONDS = 900.0
PAGE_SIZE = 50
MAX_CHATURBATE_SETS = 12
MAX_LINKS_PER_SET = 30
MAX_STRIPCHAT_ALBUM_PAGES = 10
MAX_STRIPCHAT_PHOTO_PAGES = 20
MAX_STRIPCHAT_VIDEO_PAGES = 30
MAX_CAMSODA_DETAIL_PAGES = 40
IMAGE_MAX_BYTES = 30 * 1024 * 1024
_MEDIA_CHUNK_BYTES = 64 * 1024
_MPD_SCAN_TAIL_BYTES = 4096
_MPD_TAG_BYTES_RE = re.compile(
    rb"<(?:[a-z_][\w.-]*:)?mpd(?=[\s/>])", re.IGNORECASE,
)
_CHATURBATE_CDN_DATE_RE = re.compile(
    r"^/uploads/(?:videos|photos)/(\d{4})/(\d{2})/(\d{2})/(\d{2})/(\d{2})(?:/|$)",
    re.IGNORECASE,
)
_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def normalize_platform(value: str) -> str:
    key = str(value or "").strip().lower()
    return PLATFORM_ALIASES.get(key, key)


def demo_state_key(platform: str, username: str) -> str:
    return f"{normalize_platform(platform)}::{str(username or '').strip().lower()}"


def _int_or_zero(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _http_url(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith(("http://", "https://")):
        return text
    return ""


def _iso_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _chaturbate_cdn_datetime(url: str) -> datetime | None:
    """Fecha UTC de subida codificada en la ruta del CDN de Chaturbate."""
    try:
        path = urlparse(str(url or "")).path
    except ValueError:
        return None
    match = _CHATURBATE_CDN_DATE_RE.match(path)
    if not match:
        return None
    try:
        year, month, day, hour, minute = (int(part) for part in match.groups())
        return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_free_item(item: dict) -> bool:
    """Un álbum/vídeo de pago o de club de fans no se toca."""
    if not isinstance(item, dict):
        return False
    if item.get("isDeleted") or item.get("isHidden"):
        return False
    if item.get("fan_club_only"):
        return False
    if _int_or_zero(item.get("tokens")):
        return False
    if _int_or_zero(item.get("cost")):
        return False
    mode = str(item.get("accessMode") or "").strip().lower()
    if mode:
        # En Stripchat un vídeo gratuito puede traer minFanClubTier (tier1) aunque
        # accessMode sea "free" y cost 0: manda accessMode.
        return mode == "free"
    if item.get("minFanClubTier"):
        return False
    return True


def _stripchat_video_url(video: dict) -> str:
    """URL de descarga del vídeo (la API puede traerla en videoUrl o videoUrlSource)."""
    for key in ("videoUrl", "videoUrlSource"):
        url = _http_url(video.get(key))
        if url:
            return url
    return ""


class PostsState:
    """Índice persistente de posts y fotos de perfil descargados."""

    def __init__(self, path: Path = STATE_FILE):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.data: dict[str, Any] = {"version": 1, "models": {}}
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        models = raw.get("models")
        if isinstance(models, dict):
            self.data = {"version": 1, "models": models}

    def _save_unlocked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=self.path.name + ".", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=1)
            replace_with_retry(Path(tmp_name), self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def save(self) -> None:
        with self._lock:
            self._save_unlocked()

    def model_entry(self, key: str) -> dict[str, Any]:
        with self._lock:
            models = self.data.setdefault("models", {})
            entry = models.get(key)
            if not isinstance(entry, dict):
                entry = {"items": {}, "avatar": {}, "last_scan": 0.0}
                models[key] = entry
            if not isinstance(entry.get("items"), dict):
                entry["items"] = {}
            if not isinstance(entry.get("avatar"), dict):
                entry["avatar"] = {}
            return entry

    def item(self, key: str, item_id: str) -> dict[str, Any] | None:
        value = self.model_entry(key)["items"].get(item_id)
        return value if isinstance(value, dict) else None

    def set_item(self, key: str, item_id: str, record: dict[str, Any]) -> None:
        self.model_entry(key)["items"][item_id] = dict(record)

    def avatar(self, key: str) -> dict[str, Any]:
        return self.model_entry(key)["avatar"]

    def set_avatar(self, key: str, record: dict[str, Any]) -> None:
        self.model_entry(key)["avatar"] = dict(record)

    def touch_scan(self, key: str) -> None:
        self.model_entry(key)["last_scan"] = time.time()


def effective_download_posts(settings: dict, model: Any) -> bool:
    """Ajuste por modelo si existe; si no, el global."""
    raw = getattr(model, "settings", None) or {}
    if isinstance(raw, dict) and isinstance(raw.get("download_posts"), bool):
        return bool(raw["download_posts"])
    return bool((settings or {}).get("download_posts", False))


def post_dirs(output_dir: Path, username: str) -> dict[str, Path]:
    model_dir = Path(output_dir) / safe_component(username, "modelo")
    return {
        "image": model_dir / "Posts" / "Images",
        "video": model_dir / "Posts" / "Videos",
        "avatar": model_dir / "Profile-Picture",
    }


def _empty_posts_summary() -> dict[str, dict[str, int]]:
    return {
        "videos": {"total": 0, "downloaded": 0, "missing": 0},
        "images": {"total": 0, "downloaded": 0, "missing": 0},
        "avatars": {"total": 0, "downloaded": 0, "missing": 0},
    }


def model_posts_summary(
    state: PostsState, key: str, output_dir: Path,
) -> dict[str, dict[str, int]]:
    """Cuenta entradas del índice por tipo y si su fichero sigue en disco.

    `total` son las entradas conocidas del índice (una por post, no una por
    descarga: re-descargar un borrado reutiliza la misma entrada), `downloaded`
    las que tienen fichero presente y `missing` las que faltan del disco.
    """
    summary = _empty_posts_summary()
    with state._lock:
        models = state.data.get("models") if isinstance(state.data, dict) else None
        entry = models.get(key) if isinstance(models, dict) else None
        if not isinstance(entry, dict):
            return summary
        items = dict(entry.get("items")) if isinstance(entry.get("items"), dict) else {}
        avatar = dict(entry.get("avatar")) if isinstance(entry.get("avatar"), dict) else {}
    base = Path(output_dir)
    for record in items.values():
        if not isinstance(record, dict):
            continue
        bucket = summary["videos" if record.get("kind") == "video" else "images"]
        bucket["total"] += 1
        rel = str(record.get("path") or "")
        if rel and _file_ok(base / rel):
            bucket["downloaded"] += 1
        else:
            bucket["missing"] += 1
    if avatar:
        summary["avatars"]["total"] = 1
        rel = str(avatar.get("path") or "")
        if rel and _file_ok(base / rel):
            summary["avatars"]["downloaded"] = 1
        else:
            summary["avatars"]["missing"] = 1
    return summary


def warn_missing_posts(
    printed: dict[str, tuple[int, int, int]],
    key: str,
    username: str,
    summary: dict[str, dict[str, int]],
) -> None:
    """Imprime una línea [aviso] si faltan posts, solo cuando cambia lo que falta."""
    signature = (
        int(summary["videos"]["missing"]),
        int(summary["images"]["missing"]),
        int(summary["avatars"]["missing"]),
    )
    if not any(signature):
        printed.pop(key, None)
        return
    if printed.get(key) == signature:
        return
    printed[key] = signature
    print(i18n.tr(
        "[aviso] Posts de {user}: faltan {videos} vídeo(s), {images} imagen(es) y {avatars} foto(s) de perfil",
        user=username, videos=signature[0], images=signature[1], avatars=signature[2],
    ))


def _format_media_name(
    template: str | None,
    username: str,
    platform: str,
    when: datetime | None,
    ext: str,
    settings: dict,
) -> str:
    base = filenames.format_filename(template, username, platform, when, settings)
    if base.lower().endswith(".mp4"):
        base = base[:-4]
    return base + ext


def _unique_target(directory: Path, filename: str) -> Path:
    target = directory / filename
    if not target.exists():
        return target
    stem, suffix = Path(filename).stem, Path(filename).suffix
    for index in range(2, 10000):
        candidate = directory / f"{stem}-{index}{suffix}"
        if not candidate.exists():
            return candidate
    return directory / f"{stem}-{int(time.time())}{suffix}"


def _file_ok(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


async def _download_image_bytes(conn, url: str, referer: str = "") -> bytes | None:
    headers = {
        "User-Agent": profiles.SEARCH_UA,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    }
    if _http_url(referer):
        headers["Referer"] = referer
    if _browser_for_media(conn) is not None:
        data, ctype = await _download_browser_bytes(
            conn, url, headers, max_bytes=IMAGE_MAX_BYTES,
        )
        if data is None:
            return None
        if ctype and not ctype.startswith("image/") and "octet-stream" not in ctype:
            return None
        if not profiles._image_complete(data):
            return None
        return data
    try:
        # Cada salto de redirección se valida con safe_remote_url.
        async with safe_aiohttp_get(
            conn.session, url, validate=safe_remote_url, headers=headers, timeout=30
        ) as resp:
            if resp.status != 200:
                return None
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            if ctype and not ctype.startswith("image/") and "octet-stream" not in ctype:
                return None
            buf = bytearray()
            async for chunk in resp.content.iter_chunked(128 * 1024):
                buf.extend(chunk)
                if len(buf) > IMAGE_MAX_BYTES:
                    return None
    except Exception:
        return None
    data = bytes(buf)
    if not data or not profiles._image_complete(data):
        return None
    return data


def _browser_for_media(conn):
    """Cliente de navegador para el CDN de CamSoda (huella TLS de navegador)."""
    name = str(getattr(conn, "name", "") or "").strip().lower()
    if name and name != "camsoda":
        return None
    flag = getattr(conn, "media_needs_browser_tls", None)
    if flag is False:
        return None
    getter = getattr(conn, "_browser", None)
    if not callable(getter):
        return None
    try:
        return getter(required=True)
    except TypeError:
        return getter()
    except Exception:
        return None


async def _download_browser_bytes(
    conn, url: str, headers: dict, *, max_bytes: int,
) -> tuple[bytes | None, str]:
    browser = _browser_for_media(conn)
    if browser is None:
        return None, ""
    try:
        resp = await safe_browser_get(
            browser, url, validate=safe_remote_url, headers=headers, timeout=300,
        )
    except Exception:
        return None, ""
    if int(getattr(resp, "status_code", 0) or 0) != 200:
        return None, ""
    resp_headers = getattr(resp, "headers", None) or {}
    ctype = str(
        resp_headers.get("Content-Type") or resp_headers.get("content-type") or ""
    ).lower()
    content = getattr(resp, "content", b"") or b""
    if isinstance(content, str):
        content = content.encode("utf-8")
    data = bytes(content)
    if not data or len(data) > max_bytes:
        return None, ""
    return data, ctype


def _image_extension(data: bytes) -> str:
    mime = profiles._image_mime_bytes(data)
    return _EXTENSIONS.get(mime, ".jpg")


def _write_bytes_atomic(path: Path, data: bytes) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(data)
        replace_with_retry(tmp, path)
        return True
    except OSError:
        try:
            path.with_name(path.name + ".part").unlink(missing_ok=True)
        except OSError:
            pass
        return False


async def _save_image(
    conn,
    url: str,
    referer: str,
    target_factory,
) -> tuple[Path, str] | None:
    data = await _download_image_bytes(conn, url, referer)
    if data is None:
        return None
    ext = _image_extension(data)
    target = target_factory(ext)
    if not await asyncio.to_thread(_write_bytes_atomic, target, data):
        return None
    return target, hashlib.sha256(data).hexdigest()


def _finalize_download(tmp: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    replace_with_retry(tmp, target)


def _run_ffmpeg_hls(ffmpeg_bin: str, url: str, tmp: Path, referer: str) -> bool:
    cmd = [
        ffmpeg_bin, "-y", "-loglevel", "error",
        # La lista se sirve en loopback ya validada y todas sus URI de segmentos/claves/
        # mapas apuntan a ese mismo proxy local (W-02): ffmpeg nunca habla con el remoto y
        # Python valida cada salto de redirección al descargar los medios.
        # -max_redirects 0 y la whitelist quedan como defensa en profundidad.
        "-protocol_whitelist", "http,https,tcp,tls,crypto",
        "-max_redirects", "0",
        "-user_agent", profiles.SEARCH_UA,
    ]
    if _http_url(referer):
        cmd.extend(["-referer", referer])
    cmd.extend([
        "-i", url,
        "-map", "0:v:0?", "-map", "0:a:0?",
        "-c", "copy", "-movflags", "+faststart",
        str(tmp),
    ])
    try:
        res = subprocess.run(
            cmd, capture_output=True, timeout=900, env=loopback_bypass_proxy_env(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    try:
        if res.returncode != 0 or tmp.stat().st_size <= 0:
            return False
        with tmp.open("rb") as fh:
            head = fh.read(64)
        return b"ftyp" in head
    except OSError:
        return False


def _bytes_look_like_mpd(data: bytes) -> bool:
    low = data.lower()
    if b"dash:profile" in low or b"dash+xml" in low or b"<mpd" in low:
        return True
    return bool(_MPD_TAG_BYTES_RE.search(low))


def _mpd_scan_step(tail: bytes, chunk: bytes) -> tuple[bool, bytes]:
    if _bytes_look_like_mpd(chunk) or _bytes_look_like_mpd(
        tail + chunk[:_MPD_SCAN_TAIL_BYTES]
    ):
        return True, b""
    if len(chunk) >= _MPD_SCAN_TAIL_BYTES:
        return False, chunk[-_MPD_SCAN_TAIL_BYTES:]
    return False, (tail + chunk)[-_MPD_SCAN_TAIL_BYTES:]


async def _fetch_hls_child_text(conn, url: str) -> str | None:
    """Descarga una playlist hija HLS (variante o EXT-X-MEDIA) para validarla en Python."""
    final_url = url
    try:
        async with safe_aiohttp_get(
            conn.session, url, validate=safe_remote_url,
            headers={"User-Agent": profiles.SEARCH_UA}, timeout=30,
        ) as resp:
            if resp.status != 200:
                return None
            final_url = response_final_url(resp, url)
            headers_obj = getattr(resp, "headers", None) or {}
            ctype = str(
                headers_obj.get("Content-Type")
                or getattr(resp, "content_type", "")
                or ""
            ).lower()
            if "dash+xml" in ctype or "xml" in ctype:
                return None
            raw = await read_limited_response(resp, MAX_MANIFEST_BYTES)
    except Exception:
        return None
    if raw is None:
        return None
    text = raw.decode("utf-8", "replace")
    if looks_like_mpd(text):
        return None
    return FetchedText(text, final_url)


async def _consume_validated_manifest(
    resp,
    conn,
    url: str,
    is_hls_url: bool,
    video_path: Path | None,
) -> tuple[str, str | bytes | dict[str, str] | Path | None] | None:
    """Lee la respuesta por bloques, con topes y escribiendo el vídeo en streaming."""
    mode = "manifest" if is_hls_url else None
    manifest = bytearray()
    manifest_total = 0
    head = bytearray()
    video_total = 0
    video_head = b""
    scan_tail = b""
    fh = None
    wrote_video = False
    success = False

    async def _open_video() -> None:
        nonlocal fh, wrote_video
        if video_path is None:
            return
        await asyncio.to_thread(video_path.parent.mkdir, parents=True, exist_ok=True)
        fh = await asyncio.to_thread(open, video_path, "wb")
        wrote_video = True

    async def _feed_video(chunk: bytes) -> bool:
        nonlocal video_total, video_head, scan_tail
        if not chunk:
            return True
        if video_total + len(chunk) > profiles.MAX_VIDEO_BYTES:
            return False
        if len(video_head) < 64:
            video_head = video_head + chunk[:64 - len(video_head)]
        has_mpd, scan_tail = _mpd_scan_step(scan_tail, chunk)
        if has_mpd:
            return False
        if fh is not None:
            await asyncio.to_thread(fh.write, chunk)
        video_total += len(chunk)
        return True

    async def _add_manifest(chunk: bytes) -> bool:
        nonlocal manifest_total
        if not chunk:
            return True
        if manifest_total + len(chunk) > MAX_MANIFEST_BYTES:
            return False
        manifest.extend(chunk)
        manifest_total += len(chunk)
        return True

    try:
        async for chunk in resp.content.iter_chunked(_MEDIA_CHUNK_BYTES):
            if not chunk:
                continue
            if mode == "manifest":
                if not await _add_manifest(chunk):
                    return None
                continue
            if mode == "video":
                if not await _feed_video(chunk):
                    return None
                continue
            # Aún no se sabe si es vídeo directo o manifiesto: se decide con los 64
            # primeros bytes (ftyp = MP4) sin acumular el cuerpo en memoria.
            if len(head) + len(chunk) < 64:
                head.extend(chunk)
                continue
            preview = bytes(head) + bytes(chunk[:64 - len(head)])
            if b"ftyp" in preview:
                mode = "video"
                await _open_video()
                if head:
                    if not await _feed_video(bytes(head)):
                        return None
                    head.clear()
                if not await _feed_video(chunk):
                    return None
            else:
                mode = "manifest"
                if head:
                    if not await _add_manifest(bytes(head)):
                        return None
                    head.clear()
                if not await _add_manifest(chunk):
                    return None

        if mode is None:
            if b"ftyp" in head[:64]:
                mode = "video"
                await _open_video()
                if not await _feed_video(bytes(head)):
                    return None
            else:
                mode = "manifest"
                if not await _add_manifest(bytes(head)):
                    return None

        if mode == "video":
            if fh is not None:
                await asyncio.to_thread(fh.close)
                fh = None
            if video_total <= 0 or b"ftyp" not in video_head:
                return None
            success = True
            return ("mp4", video_path if video_path is not None else None)

        body = bytes(manifest)
        text = body.decode("utf-8", "replace")
        if looks_like_mpd(text):
            return None
        if is_hls_playlist(text):
            playlists = await resolve_validated_hls_playlist(
                text, url,
                fetch_text=lambda child_url: _fetch_hls_child_text(conn, child_url),
                validate=safe_remote_url,
            )
            if playlists is None:
                return None
            success = True
            return ("hls", playlists)
        if b"ftyp" in body[:64]:
            if video_path is not None:
                wrote_video = True
                await asyncio.to_thread(_write_download_bytes, video_path, body)
                success = True
                return ("mp4", video_path)
            success = True
            return ("mp4", body)
        return None
    finally:
        if fh is not None:
            try:
                await asyncio.to_thread(fh.close)
            except OSError:
                pass
        if video_path is not None and wrote_video and not success:
            try:
                await asyncio.to_thread(video_path.unlink, missing_ok=True)
            except OSError:
                pass


async def _fetch_validated_manifest(
    conn, url: str, *, video_path: Path | None = None,
) -> tuple[str, str | bytes | dict[str, str] | Path | None] | None:
    """Descarga y valida el manifiesto una sola vez, incluidas las playlists hijas HLS.

    Devuelve `("hls", playlists)` o `("mp4", ruta/bytes)` si el cuerpo es válido; None si
    no. La decisión se toma sobre los bytes crudos (no sobre el texto decodificado con el
    charset del `Content-Type`) y sobre las cabeceras, igual que olfatea ffmpeg. Un cuerpo
    MPD en cualquier posición o un `Content-Type` XML/DASH se rechazan antes de ffmpeg;
    para HLS se revisan segmentos, claves/mapas y URI= en cada nivel: si es una maestra se
    resuelven y validan sus variantes y audios EXT-X-MEDIA en Python (W-01), de modo que
    ffmpeg solo recibe playlists ya validadas desde un servidor local loopback cuyas URI
    de medios apuntan a ese mismo proxy y se descargan validando cada redirección (W-02).
    Los cuerpos se leen por bloques: los manifiestos tienen tope `MAX_MANIFEST_BYTES`
    (unos MB) y el vídeo directo se escribe en streaming a `video_path` con el tope
    compartido `profiles.MAX_VIDEO_BYTES`, sin cargarlo entero en memoria (W-03).
    """
    path_only = url.split("?", 1)[0].split("#", 1)[0].lower()
    is_hls_url = path_only.endswith(".m3u8")
    try:
        async with safe_aiohttp_get(
            conn.session, url, validate=safe_remote_url,
            headers={"User-Agent": profiles.SEARCH_UA}, timeout=30,
        ) as resp:
            if resp.status != 200:
                return None
            headers_obj = getattr(resp, "headers", None) or {}
            ctype = str(
                headers_obj.get("Content-Type")
                or getattr(resp, "content_type", "")
                or ""
            ).lower()
            if "dash+xml" in ctype or "xml" in ctype:
                return None
            if not is_hls_url and ("mpegurl" in ctype or "m3u8" in ctype):
                return None
            return await _consume_validated_manifest(
                resp, conn, response_final_url(resp, url), is_hls_url, video_path,
            )
    except Exception:
        return None


async def _validate_media_manifest(conn, url: str) -> bool:
    """True si el cuerpo remoto es una lista HLS clara o un MP4 directo; falla cerrado."""
    return await _fetch_validated_manifest(conn, url) is not None


def _write_download_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


async def _run_validated_manifest(
    manifest: tuple[str, str | bytes | dict[str, str] | Path | None],
    url: str,
    tmp: Path,
    ffmpeg_bin: str,
    referer: str,
    *,
    upstream_headers: dict[str, str] | None = None,
    proxy: str | None = None,
) -> bool:
    """Ejecuta ffmpeg sobre una copia local del manifiesto validado (o guarda el MP4)."""
    kind, payload = manifest
    if kind == "mp4":
        if isinstance(payload, (bytes, bytearray)):
            await asyncio.to_thread(_write_download_bytes, tmp, bytes(payload))
            return True
        return await asyncio.to_thread(_file_ok, tmp)
    if not ffmpeg_bin:
        return False
    playlists = (
        payload if isinstance(payload, dict)
        else rewrite_hls_playlist_urls(str(payload), url)
    )
    with local_validated_playlist_url(
        playlists,
        validate=safe_remote_url,
        headers=upstream_headers,
        proxy=proxy,
    ) as local_url:
        return await asyncio.to_thread(
            _run_ffmpeg_hls, ffmpeg_bin, local_url, tmp, referer,
        )


async def _download_browser_video(
    conn, url: str, tmp: Path, referer: str,
) -> bool:
    headers = {
        "User-Agent": profiles.SEARCH_UA,
        "Accept": "video/mp4,video/*;q=0.9,*/*;q=0.8",
    }
    if _http_url(referer):
        headers["Referer"] = referer
    data, ctype = await _download_browser_bytes(
        conn, url, headers, max_bytes=profiles.MAX_VIDEO_BYTES,
    )
    if data is None:
        return False
    if ctype and not (ctype.startswith("video/") or "octet-stream" in ctype):
        return False
    if b"ftyp" not in data[:64]:
        return False
    try:
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
    except OSError:
        return False
    return True


async def _download_video(
    conn,
    url: str,
    target: Path,
    ffmpeg_bin: str,
    referer: str,
) -> bool:
    if not _http_url(url) or not await safe_remote_url(url):
        return False
    path_only = url.split("?", 1)[0].split("#", 1)[0].lower()
    # Decisión conservadora (P-01/Q-04): solo vídeo directo (.mp4/.m4v/.mov) y HLS
    # (.m3u8). `.m3u` (no `.m3u8`), `.mpd`, otras extensiones y URLs de vídeo sin
    # extensión se rechazan antes de abrir la URL o llamar a ffmpeg, aunque antes pasaran
    # por el camino de manifiesto. Si una plataforma emitiera esas URLs, su vídeo se
    # omitiría en silencio; hoy ninguna plataforma de posts lo hace.
    is_hls = path_only.endswith(".m3u8")
    is_direct_video = path_only.endswith((".mp4", ".m4v", ".mov"))
    if not (is_hls or is_direct_video):
        return False
    tmp = target.with_name(target.stem + ".part" + target.suffix)
    settings = getattr(conn, "settings", None)
    proxy = (
        str(settings.get("proxy_url") or "").strip()
        if isinstance(settings, dict) else ""
    )
    upstream_headers = {"User-Agent": profiles.SEARCH_UA}
    if _http_url(referer):
        upstream_headers["Referer"] = referer
    try:
        if is_hls:
            manifest = await _fetch_validated_manifest(conn, url, video_path=tmp)
            if manifest is None:
                return False
            ok = await _run_validated_manifest(
                manifest, url, tmp, ffmpeg_bin, referer,
                upstream_headers=upstream_headers, proxy=proxy or None,
            )
        elif _browser_for_media(conn) is not None:
            ok = await _download_browser_video(conn, url, tmp, referer)
        else:
            ok = await profiles._download_video(conn, url, target, referer)
            if not ok and ffmpeg_bin:
                manifest = await _fetch_validated_manifest(conn, url, video_path=tmp)
                if manifest is None:
                    return False
                ok = await _run_validated_manifest(
                    manifest, url, tmp, ffmpeg_bin, referer,
                    upstream_headers=upstream_headers, proxy=proxy or None,
                )
        if not ok:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            return False
        if tmp.exists() and tmp != target:
            await asyncio.to_thread(_finalize_download, tmp, target)
        return await asyncio.to_thread(_file_ok, target)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


async def _json_get(conn, url: str, headers: dict) -> Any:
    host = urlparse(url).netloc
    remaining = _HostThrottle.cooldown_remaining(host)
    if remaining > 0:
        raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                  platform="Stripchat"), retry_after=remaining)
    status: int | None = None
    try:
        async with safe_aiohttp_get(
            conn.session, url, validate=safe_remote_url, headers=headers, timeout=20,
        ) as resp:
            status = int(resp.status)
            if status == 429:
                headers_obj = getattr(resp, "headers", None) or {}
                retry_after = 90.0
                try:
                    raw = headers_obj.get("Retry-After") or headers_obj.get("retry-after")
                    if raw is not None:
                        retry_after = max(5.0, min(600.0, float(raw)))
                except (TypeError, ValueError):
                    pass
                _HostThrottle.set_cooldown(host, retry_after)
                raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                          platform="Stripchat"), retry_after=retry_after)
            if status == 200:
                return await resp.json(content_type=None)
    except RateLimited:
        raise
    except UnsafeRemoteUrl:
        raise
    except Exception:
        status = None
    if status in (None, 403, 503):
        fetch = getattr(conn, "_browser_fetch", None)
        if callable(fetch):
            try:
                fetched = await fetch(url, headers=headers, timeout=20)
            except Exception:
                fetched = None
            if fetched and fetched[0] == 200:
                try:
                    return json.loads(fetched[2].decode("utf-8", "replace"))
                except ValueError:
                    return None
            if fetched and fetched[0] == 429:
                _HostThrottle.set_cooldown(host, 90.0)
                raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                          platform="Stripchat"), retry_after=90.0)
    return None


async def _fetch_chaturbate(conn, username: str) -> dict[str, Any]:
    status, data = await conn._api_get_json(
        f"https://chaturbate.com/api/biocontext/{quote(username)}/"
    )
    if status != 200 or not isinstance(data, dict):
        return {"ok": False, "msg": i18n.tr("Chaturbate no devolvió el perfil (HTTP {status}).",
                                             status=status)}
    posts: list[dict[str, Any]] = []
    resolver = getattr(conn, "photo_video_links", None)
    seen_sets = 0
    for item in data.get("photo_sets") or []:
        if not isinstance(item, dict) or not _is_free_item(item):
            continue
        set_id = item.get("id")
        if set_id is None:
            continue
        if seen_sets >= MAX_CHATURBATE_SETS:
            break
        seen_sets += 1
        is_video = bool(item.get("is_video")) or _int_or_zero(item.get("num_videos")) > 0
        links: list[str] = []
        if callable(resolver):
            try:
                links = await resolver(set_id)
            except RateLimited:
                raise
            except Exception:
                links = []
        for index, link in enumerate(links[:MAX_LINKS_PER_SET]):
            url = _http_url(link)
            if not url:
                continue
            path_only = url.split("?", 1)[0].lower()
            kind = "video" if is_video or path_only.endswith((".mp4", ".m3u8")) else "photo"
            posts.append({
                "id": f"chaturbate:set:{set_id}:{index}",
                "kind": kind,
                "url": url,
                "referer": f"https://chaturbate.com/{quote(username)}/",
                "created_at": _chaturbate_cdn_datetime(url),
            })
    return {
        "ok": True,
        "avatar_url": f"https://thumb.live.mmcdn.com/ri/{quote(username)}.jpg",
        "avatar_date": None,
        "posts": posts,
    }


async def _stripchat_json(conn, url: str, referer: str) -> Any:
    host = "es.stripchat.com"
    remaining = _HostThrottle.cooldown_remaining(host)
    if remaining > 0:
        raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                  platform="Stripchat"), retry_after=remaining)
    await _HostThrottle.wait(host, 0.4, priority=0)
    headers = {
        "User-Agent": str(conn.headers.get("User-Agent") or profiles.SEARCH_UA),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": str(conn.headers.get("Accept-Language") or "es-ES,es;q=0.9,en;q=0.8"),
        "Referer": referer,
        "Origin": "https://es.stripchat.com",
        "X-Requested-With": "XMLHttpRequest",
    }
    return await _json_get(conn, url, headers)


async def _fetch_stripchat(conn, username: str) -> dict[str, Any]:
    try:
        return await _fetch_stripchat_data(conn, username)
    except UnsafeRemoteUrl:
        return {
            "ok": False,
            "security_blocked": True,
            "msg": i18n.tr("Stripchat bloqueó una redirección por seguridad."),
        }


async def _fetch_stripchat_data(conn, username: str) -> dict[str, Any]:
    base = "https://es.stripchat.com"
    referer = f"{base}/{quote(username)}"
    info = await _stripchat_json(conn, f"{base}/api/front/users/user-ids/{quote(username)}", referer)
    uid = info.get("id") if isinstance(info, dict) else None
    if not uid:
        return {"ok": False, "msg": i18n.tr("Stripchat no encontró a esa modelo.")}
    prof = await _stripchat_json(conn, f"{base}/api/front/v2/users/{uid}/profile", referer)
    profile_item = prof.get("item") if isinstance(prof, dict) and isinstance(prof.get("item"), dict) else {}
    avatar_url = (
        _http_url(profile_item.get("avatarUrlOriginal"))
        or _http_url(profile_item.get("avatarUrl"))
        or None
    )
    avatar_date = (
        _iso_datetime(profile_item.get("avatarUpdatedAt"))
        or _iso_datetime(profile_item.get("createdAt"))
        or _iso_datetime(profile_item.get("updatedAt"))
    )

    posts: list[dict[str, Any]] = []
    # Álbumes públicos y gratuitos
    album_offset = 0
    for _album_page in range(MAX_STRIPCHAT_ALBUM_PAGES):
        data = await _stripchat_json(
            conn, f"{base}/api/front/v2/users/{uid}/albums?limit={PAGE_SIZE}&offset={album_offset}", referer
        )
        albums = data.get("albums") if isinstance(data, dict) else None
        if not isinstance(albums, list) or not albums:
            break
        for album in albums:
            if not isinstance(album, dict) or not _is_free_item(album):
                continue
            album_id = album.get("id")
            if album_id is None:
                continue
            photo_offset = 0
            for _photo_page in range(MAX_STRIPCHAT_PHOTO_PAGES):
                pdata = await _stripchat_json(
                    conn,
                    f"{base}/api/front/users/{uid}/albums/{album_id}/photos"
                    f"?limit=100&offset={photo_offset}",
                    referer,
                )
                photos = pdata.get("photos") if isinstance(pdata, dict) else None
                if not isinstance(photos, list) or not photos:
                    break
                for photo in photos:
                    if not isinstance(photo, dict) or photo.get("isDeleted") or photo.get("isHidden"):
                        continue
                    status = str(photo.get("status") or "").strip().lower()
                    if status and status != "approved":
                        continue
                    url = (
                        _http_url(photo.get("url"))
                        or _http_url(photo.get("urlPreview"))
                        or _http_url(photo.get("urlThumb"))
                    )
                    if not url:
                        continue
                    photo_id = photo.get("id")
                    posts.append({
                        "id": f"stripchat:photo:{photo_id or hashlib.sha1(url.encode()).hexdigest()[:12]}",
                        "kind": "photo",
                        "url": url,
                        "referer": referer,
                        "created_at": _iso_datetime(photo.get("createdAt")),
                    })
                photo_offset += len(photos)
                if len(photos) < 100:
                    break
        album_offset += len(albums)
        total = data.get("totalItems") if isinstance(data, dict) else None
        if len(albums) < PAGE_SIZE or (isinstance(total, int) and album_offset >= total):
            break

    # Vídeos públicos y gratuitos
    video_offset = 0
    for _video_page in range(MAX_STRIPCHAT_VIDEO_PAGES):
        vdata = await _stripchat_json(
            conn, f"{base}/api/front/v2/users/{uid}/videos?limit={PAGE_SIZE}&offset={video_offset}", referer
        )
        videos = vdata.get("videos") if isinstance(vdata, dict) else None
        if not isinstance(videos, list) or not videos:
            break
        for video in videos:
            if not isinstance(video, dict) or not _is_free_item(video):
                continue
            status = str(video.get("status") or "").strip().lower()
            if status and status not in ("ready", "approved", "published", "public"):
                continue
            url = _stripchat_video_url(video)
            if not url:
                continue
            posts.append({
                "id": f"stripchat:video:{video.get('id')}",
                "kind": "video",
                "url": url,
                "referer": referer,
                "created_at": _iso_datetime(video.get("createdAt")),
            })
        video_offset += len(videos)
        total = vdata.get("totalItems") if isinstance(vdata, dict) else None
        if len(videos) < PAGE_SIZE or (_int_or_zero(total) and video_offset >= _int_or_zero(total)):
            break

    return {"ok": True, "avatar_url": avatar_url, "avatar_date": avatar_date, "posts": posts}


async def _fetch_amateurtv(conn, username: str) -> dict[str, Any]:
    try:
        prof = await profiles._amateur(conn, username)
    except Exception as exc:
        return {"ok": False, "msg": i18n.tr("No se pudo leer el perfil de AmateurTV: {exc}", exc=exc)}
    if not isinstance(prof, dict) or not prof.get("ok"):
        return {"ok": False, "msg": str((prof or {}).get("msg") or i18n.tr("No se encontró el perfil."))}
    return {
        "ok": True,
        "avatar_url": _http_url(prof.get("avatar_url")) or None,
        "avatar_date": None,
        "posts": [],
    }


def _camsoda_entry_free(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    if str(entry.get("status") or "").strip().lower() != "approved":
        return False
    raw_price = entry.get("token_price", 0)
    if raw_price is None:
        raw_price = 0
    try:
        price = int(raw_price)
    except (TypeError, ValueError):
        return False
    if price != 0:
        return False
    if entry.get("fanclub_access_level") is not None:
        return False
    if entry.get("isDeleted") or entry.get("is_deleted"):
        return False
    return True


def _camsoda_is_video(entry: dict, media: dict, item: dict) -> bool:
    for source in (item, media, entry):
        flag = source.get("is_video")
        if isinstance(flag, bool):
            return flag
    for source in (item, media, entry):
        kind = str(
            source.get("type_name") or source.get("type")
            or source.get("media_type") or ""
        ).strip().lower()
        if kind in ("videos", "video"):
            return True
        if kind in ("pictures", "picture", "photos", "photo", "images", "image"):
            return False
    path = str(item.get("url") or item.get("hls_url") or "").split("?", 1)[0].lower()
    return path.endswith((".mp4", ".m4v", ".mov", ".m3u8"))


def _camsoda_entry_known(
    state: PostsState | None,
    key: str | None,
    entry_id: str,
    *,
    expected_count: int = 1,
    output_dir: Path | None = None,
    redownload: bool = False,
) -> bool:
    if state is None or not key or not entry_id:
        return False
    data = getattr(state, "data", None)
    if not isinstance(data, dict):
        return False
    lock = getattr(state, "_lock", None)

    def _scan() -> bool:
        models = data.get("models")
        entry = models.get(key) if isinstance(models, dict) else None
        items = entry.get("items") if isinstance(entry, dict) else None
        if not isinstance(items, dict):
            return False
        candidates = {f"camsoda:video:{entry_id}", f"camsoda:item:{entry_id}"}
        needle = f"/{entry_id}/"
        matched: list[dict] = []
        for item_id, record in items.items():
            if not isinstance(record, dict):
                continue
            if (
                item_id in candidates
                or str(record.get("group") or record.get("entry_id") or "") == entry_id
                or needle in str(record.get("url") or "")
            ):
                matched.append(record)
        if len(matched) < max(1, int(expected_count or 1)):
            return False
        if redownload and output_dir is not None:
            base = Path(output_dir)
            for record in matched:
                rel = str(record.get("path") or "")
                if not rel or not _file_ok(base / rel):
                    return False
        return True

    if lock is not None:
        with lock:
            return _scan()
    return _scan()


def _camsoda_page_headers(conn, referer: str) -> dict:
    base = getattr(conn, "headers", None)
    headers = dict(base) if isinstance(base, dict) else {}
    headers.setdefault(
        "Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    )
    if referer:
        headers["Referer"] = referer
    return headers


async def _camsoda_wait_host(conn, host: str) -> None:
    waiter = getattr(conn, "_wait_host", None)
    if callable(waiter):
        await waiter(host)
        return
    remaining = _HostThrottle.cooldown_remaining(host)
    if remaining > 0:
        raise RateLimited(
            i18n.tr("{platform} bloquea por exceso de peticiones (429)", platform="CamSoda"),
            retry_after=remaining,
        )
    await _HostThrottle.wait(host, 0.4, priority=0)


async def _camsoda_page(
    conn, browser, url: str, referer: str,
) -> tuple[str | None, int]:
    from platforms.camsoda import _parse_retry_after

    host = urlparse(url).netloc or "www.camsoda.com"
    await _camsoda_wait_host(conn, host)
    headers = _camsoda_page_headers(conn, referer)
    try:
        resp = await safe_browser_get(
            browser, url, validate=safe_remote_url, headers=headers, timeout=15,
        )
    except (UnsafeRemoteUrl, RateLimited):
        raise
    except Exception:
        return None, 0
    status = int(getattr(resp, "status_code", 0) or 0)
    if status == 429:
        retry_after = _parse_retry_after(getattr(resp, "headers", None) or {})
        _HostThrottle.set_cooldown(host, retry_after)
        raise RateLimited(
            i18n.tr("{platform} bloquea por exceso de peticiones (429)", platform="CamSoda"),
            retry_after=retry_after,
        )
    if status != 200:
        return None, status
    content = getattr(resp, "content", b"") or b""
    if isinstance(content, (bytes, bytearray)):
        text = bytes(content).decode("utf-8", "replace")
    else:
        text = str(content)
    return text, status


async def _fetch_camsoda(
    conn,
    username: str,
    *,
    state: PostsState | None = None,
    key: str | None = None,
    skip_known: bool = True,
    output_dir: Path | None = None,
    redownload: bool = False,
) -> dict[str, Any]:
    try:
        return await _fetch_camsoda_data(
            conn, username, state=state, key=key, skip_known=skip_known,
            output_dir=output_dir, redownload=redownload,
        )
    except UnsafeRemoteUrl:
        return {
            "ok": False,
            "security_blocked": True,
            "msg": i18n.tr("CamSoda bloqueó una redirección por seguridad."),
        }


async def _fetch_camsoda_data(
    conn,
    username: str,
    *,
    state: PostsState | None,
    key: str | None,
    skip_known: bool,
    output_dir: Path | None,
    redownload: bool,
) -> dict[str, Any]:
    from platforms.camsoda import _preloaded_state, _room_from_state

    browser = _browser_for_media(conn)
    if browser is None and callable(getattr(conn, "_browser", None)):
        try:
            browser = conn._browser(required=True)
        except TypeError:
            browser = conn._browser()
        except Exception:
            browser = None
    if browser is None:
        return {
            "ok": False,
            "msg": i18n.tr("CamSoda no devolvió el perfil (HTTP {status}).", status=0),
        }
    base = "https://www.camsoda.com"
    user_path = quote(str(username or "").strip(), safe="")
    profile_url = f"{base}/es/{user_path}"
    html_text, status = await _camsoda_page(conn, browser, profile_url, f"{base}/es/")
    if html_text is None:
        return {
            "ok": False,
            "msg": i18n.tr("CamSoda no devolvió el perfil (HTTP {status}).", status=status),
        }
    page_state = _preloaded_state(html_text)
    room = _room_from_state(page_state, username) if isinstance(page_state, dict) else None
    if not isinstance(room, dict):
        return {"ok": False, "msg": i18n.tr("No se encontró el perfil.")}
    user = room.get("user") if isinstance(room.get("user"), dict) else {}
    avatar_url = (
        _http_url(user.get("avatarUrl"))
        or _http_url(user.get("profilePictureThumbUrl"))
        or None
    )
    avatar_date = _iso_datetime(user.get("createdAt")) or _iso_datetime(room.get("createdAt"))
    entries = room.get("userMediaList")
    if not isinstance(entries, list):
        entries = []
    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    detail_pages = 0
    for entry in entries:
        if detail_pages >= MAX_CAMSODA_DETAIL_PAGES:
            break
        if not _camsoda_entry_free(entry):
            continue
        entry_id = entry.get("id")
        slug = str(entry.get("slug") or "").strip()
        if entry_id is None or not slug:
            continue
        entry_id_str = str(entry_id)
        expected_count = _int_or_zero(entry.get("item_count")) or 1
        if skip_known and _camsoda_entry_known(
            state, key, entry_id_str,
            expected_count=expected_count,
            output_dir=output_dir,
            redownload=redownload,
        ):
            continue
        detail_url = (
            f"{profile_url}/media/{quote(slug, safe='-_.~')}/"
            f"{quote(entry_id_str, safe='-_.~')}"
        )
        detail_html, _status = await _camsoda_page(conn, browser, detail_url, profile_url)
        detail_pages += 1
        if detail_html is None:
            continue
        detail_state = _preloaded_state(detail_html)
        media = None
        if isinstance(detail_state, dict):
            page = detail_state.get("mediaItemPage")
            if isinstance(page, dict):
                media = page.get("media")
        if not isinstance(media, dict):
            continue
        if str(media.get("access_type") or "").strip().lower() != "free":
            continue
        items = media.get("items")
        if not isinstance(items, list):
            continue
        when = (
            _iso_datetime(entry.get("created_at_iso8601"))
            or _iso_datetime(entry.get("created_at"))
            or _iso_datetime(media.get("created_at_iso8601"))
            or _iso_datetime(media.get("created_at"))
        )
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            is_video = _camsoda_is_video(entry, media, item)
            url = _http_url(item.get("url"))
            if is_video and not url:
                url = _http_url(item.get("hls_url"))
            if not url:
                continue
            item_when = when or (
                _iso_datetime(item.get("created_at_iso8601"))
                or _iso_datetime(item.get("created_at"))
            )
            if is_video:
                post_id = f"camsoda:video:{entry_id_str}"
            else:
                item_id = item.get("id")
                if item_id is None:
                    item_id = f"{entry_id_str}:{index}"
                post_id = f"camsoda:item:{item_id}"
            if post_id in seen_ids:
                post_id = f"{post_id}:{index}"
            seen_ids.add(post_id)
            found.append({
                "id": post_id,
                "kind": "video" if is_video else "photo",
                "url": url,
                "referer": detail_url,
                "created_at": item_when,
                "group": entry_id_str,
            })
    return {
        "ok": True,
        "avatar_url": avatar_url,
        "avatar_date": avatar_date,
        "posts": found,
    }


def _accepts_post_fetch_kwargs(fn, *names: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return True
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return True
    return all(name in params for name in (names or ("state",)))


async def fetch_model_posts(
    conn,
    platform: str,
    username: str,
    *,
    state: PostsState | None = None,
    key: str | None = None,
    skip_known: bool = True,
    output_dir: Path | None = None,
    redownload: bool = False,
) -> dict[str, Any]:
    plat = normalize_platform(platform)
    if conn is None:
        return {"ok": False, "msg": i18n.tr("Plataforma no soportada.")}
    if plat == "chaturbate":
        return await _fetch_chaturbate(conn, username)
    if plat == "stripchat":
        return await _fetch_stripchat(conn, username)
    if plat == "amateurtv":
        return await _fetch_amateurtv(conn, username)
    if plat == "camsoda":
        if _accepts_post_fetch_kwargs(
            _fetch_camsoda, "state", "output_dir", "redownload",
        ):
            return await _fetch_camsoda(
                conn, username, state=state, key=key, skip_known=skip_known,
                output_dir=output_dir, redownload=redownload,
            )
        return await _fetch_camsoda(conn, username)
    return {"ok": True, "avatar_url": None, "avatar_date": None, "posts": []}


def _make_target_factory(
    directory: Path,
    template: str | None,
    username: str,
    platform: str,
    when: datetime | None,
    settings: dict,
    recorded_path: Path | None,
):
    def factory(ext: str) -> Path:
        if recorded_path is not None:
            return recorded_path
        filename = _format_media_name(template, username, platform, when, ext, settings)
        return _unique_target(directory, filename)
    return factory


async def _handle_avatar(
    conn,
    state: PostsState,
    key: str,
    platform: str,
    username: str,
    avatar_url: str,
    dirs: dict[str, Path],
    output_dir: Path,
    template: str | None,
    settings: dict,
    redownload_missing: bool,
    when: datetime | None = None,
) -> bool:
    if not avatar_url:
        return False
    name_when = when or datetime.now(timezone.utc)
    prev = state.avatar(key)
    prev_path = output_dir / str(prev.get("path") or "") if prev.get("path") else None
    exists = prev_path is not None and await asyncio.to_thread(_file_ok, prev_path)
    same_url = prev.get("url") == avatar_url
    if same_url and not exists and not redownload_missing:
        return False  # recordado aunque se haya borrado el archivo
    if same_url and exists:
        # Misma URL pero el CDN puede cambiar el contenido (Chaturbate): comparar hash.
        data = await _download_image_bytes(conn, avatar_url, referer="")
        if data is None:
            return False
        digest = hashlib.sha256(data).hexdigest()
        if digest == prev.get("hash"):
            return False
        ext = _image_extension(data)
        directory = dirs["avatar"]
        await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)
        filename = _format_media_name(template, username, platform, name_when, ext, settings)
        target = _unique_target(directory, filename)
        if not await asyncio.to_thread(_write_bytes_atomic, target, data):
            return False
        state.set_avatar(key, {
            "url": avatar_url,
            "path": target.relative_to(output_dir).as_posix(),
            "hash": digest,
        })
        return True
    recorded_path = prev_path if (same_url and redownload_missing and prev_path is not None) else None
    res = await _save_image(
        conn,
        avatar_url,
        "",
        _make_target_factory(
            dirs["avatar"], template, username, platform,
            name_when, settings, recorded_path,
        ),
    )
    if res is None:
        return False
    target, digest = res
    state.set_avatar(key, {
        "url": avatar_url,
        "path": target.relative_to(output_dir).as_posix(),
        "hash": digest,
    })
    return True


async def _handle_post_item(
    conn,
    state: PostsState,
    key: str,
    platform: str,
    username: str,
    item: dict[str, Any],
    dirs: dict[str, Path],
    output_dir: Path,
    template: str | None,
    settings: dict,
    ffmpeg_bin: str,
    redownload_missing: bool,
) -> bool:
    item_id = str(item.get("id") or "")
    kind = "video" if item.get("kind") == "video" else "photo"
    url = _http_url(item.get("url"))
    if not item_id or not url:
        return False
    prev = state.item(key, item_id)
    recorded_path = None
    if prev:
        rel = str(prev.get("path") or "")
        prev_path = output_dir / rel if rel else None
        if prev_path is not None and await asyncio.to_thread(_file_ok, prev_path):
            return False  # ya descargado
        if not redownload_missing:
            return False  # borrado por el usuario: se recuerda y no se vuelve a bajar
        recorded_path = prev_path
    referer = str(item.get("referer") or "")
    when = item.get("created_at") or datetime.now(timezone.utc)
    if kind == "video":
        directory = dirs["video"]
        await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)
        if recorded_path is not None:
            target = recorded_path
        else:
            filename = _format_media_name(template, username, platform, when, ".mp4", settings)
            target = _unique_target(directory, filename)
        ok = await _download_video(conn, url, target, ffmpeg_bin, referer)
        if not ok:
            return False
    else:
        res = await _save_image(
            conn, url, referer,
            _make_target_factory(
                dirs["image"], template, username, platform, when, settings, recorded_path,
            ),
        )
        if res is None:
            return False
        target, _digest = res
    record = {
        "path": target.relative_to(output_dir).as_posix(),
        "kind": kind,
        "url": url,
        "saved_at": time.time(),
    }
    if item.get("group"):
        record["group"] = str(item.get("group"))
    state.set_item(key, item_id, record)
    return True


async def sync_model_posts(
    connectors: dict[str, Any],
    platform: str,
    username: str,
    model_key: str,
    model_settings: dict[str, Any] | None,
    settings: dict[str, Any],
    output_dir: Path,
    state: PostsState,
    ffmpeg_bin: str = "ffmpeg",
    stop_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Revisa un modelo y descarga sus posts y foto de perfil nuevos. Devuelve un resumen."""
    plat = normalize_platform(platform)
    conn = connectors.get(plat) or connectors.get(platform.lower())
    key = model_key or demo_state_key(plat, username)
    redownload = bool(settings.get("posts_redownload_missing", False))
    if plat == "camsoda" and _accepts_post_fetch_kwargs(
        fetch_model_posts, "state", "output_dir", "redownload",
    ):
        result = await fetch_model_posts(
            conn, plat, username, state=state, key=key, skip_known=True,
            output_dir=Path(output_dir), redownload=redownload,
        )
    else:
        result = await fetch_model_posts(conn, plat, username)
    summary = {"ok": bool(result.get("ok")), "photos": 0, "videos": 0, "avatar": False,
               "msg": result.get("msg")}
    if not summary["ok"]:
        return summary
    ms = model_settings if isinstance(model_settings, dict) else {}
    template = ms.get("filename_template") or settings.get("filename_template") or filenames.DEFAULT_FILENAME_TEMPLATE
    settings_for_names = {
        **settings,
        "timezone_offset_hours": settings.get("timezone_offset_hours", 1),
        "timezone_label": settings.get("timezone_label", "+01_00"),
    }
    dirs = post_dirs(Path(output_dir), username)

    avatar_url = str(result.get("avatar_url") or "")
    avatar_when = result.get("avatar_date")
    if isinstance(avatar_when, str):
        avatar_when = _iso_datetime(avatar_when)
    elif not isinstance(avatar_when, datetime):
        avatar_when = None
    completed = False
    try:
        if avatar_url:
            try:
                summary["avatar"] = await _handle_avatar(
                    conn, state, key, PLATFORM_NAMES.get(plat, plat.title()), username,
                    avatar_url, dirs, Path(output_dir), template, settings_for_names, redownload,
                    avatar_when,
                )
            except RateLimited:
                raise
            except Exception as exc:
                print(i18n.tr("[!] Posts: no se pudo guardar la foto de perfil de {user}: {exc}",
                              user=username, exc=exc))

        for item in result.get("posts") or []:
            if stop_event is not None and stop_event.is_set():
                break
            try:
                saved = await _handle_post_item(
                    conn, state, key, PLATFORM_NAMES.get(plat, plat.title()), username,
                    item, dirs, Path(output_dir), template, settings_for_names,
                    ffmpeg_bin, redownload,
                )
            except RateLimited:
                raise
            except Exception as exc:
                print(i18n.tr("[!] Posts: error al descargar un elemento de {user}: {exc}",
                              user=username, exc=exc))
                saved = False
            if saved:
                summary["videos" if item.get("kind") == "video" else "photos"] += 1
        completed = True
    finally:
        # Un solo guardado por modelo (y en un hilo) en vez de reescribir el índice por cada foto/vídeo.
        # Si el escaneo se aborta (RateLimited/cancelación) no se toca last_scan ni se guarda,
        # para no enmascarar la excepción original con un fallo de save().
        if completed:
            state.touch_scan(key)
            await asyncio.to_thread(state.save)
    return summary


async def posts_loop(
    config_mgr,
    connectors: dict[str, Any],
    session_mgr,
    stop_event: asyncio.Event,
    interval_sec: float = SCAN_INTERVAL_SECONDS,
    initial_delay: float = 10.0,
    poll_interval: float = 60.0,
    pacing: float = 3.0,
) -> None:
    """Sincroniza posts de los modelos activos (no pausados y dentro del foco)."""
    state = PostsState()
    last_checked: dict[str, float] = {}
    platform_until: dict[str, float] = {}
    missing_warned: dict[str, tuple[int, int, int]] = {}
    if initial_delay > 0:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=initial_delay)
            return
        except asyncio.TimeoutError:
            pass
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(config_mgr.reload)
            settings = config_mgr.data.get("settings", {})
            paths = config_mgr.data.get("paths", {})
            output_dir = Path(paths.get("output_dir") or ".")
            ffmpeg_bin = str(paths.get("ffmpeg_path") or "").strip()
            if not ffmpeg_bin:
                from core.config_manager import bundled_ffmpeg
                ffmpeg_bin = bundled_ffmpeg() or "ffmpeg"
            store = models_store.get_store()
            store.reload_if_changed()
            focus = set(getattr(getattr(session_mgr, "state", None), "focus_models", ()) or ())
            now = time.time()
            due = []
            for model in store.all():
                if not model.enabled:
                    continue
                if focus and model.key not in focus:
                    continue
                if not effective_download_posts(settings, model):
                    continue
                plat = normalize_platform(model.platform)
                if platform_until.get(plat, 0.0) > now:
                    continue
                last = last_checked.get(model.key, 0.0)
                if now - last >= interval_sec:
                    due.append((last, model.key, model))
            if due:
                due.sort(key=lambda x: (x[0], x[1]))
                _last, key, model = due[0]
                last_checked[key] = time.time()
                try:
                    summary = await sync_model_posts(
                        connectors, model.platform, model.username, model.key,
                        model.settings, settings, output_dir, state, ffmpeg_bin, stop_event,
                    )
                except RateLimited as exc:
                    cooldown = max(30.0, float(getattr(exc, "retry_after", 90.0) or 90.0))
                    now_rl = time.time()
                    plat = normalize_platform(model.platform)
                    platform_until[plat] = max(platform_until.get(plat, 0.0), now_rl + cooldown)
                    last_checked[key] = now_rl + cooldown - interval_sec
                    msg = i18n.tr("La plataforma est\u00e1 limitando las peticiones; se reintentar\u00e1 m\u00e1s tarde.")
                    print(i18n.tr("[i] Posts de {user}: {msg}", user=model.username, msg=msg))
                    continue
                if summary.get("ok"):
                    saved = summary["photos"] + summary["videos"] + (1 if summary["avatar"] else 0)
                    if saved:
                        print(i18n.tr("[+] Posts de {user}: {photos} foto(s), {videos} vídeo(s), foto de perfil: {avatar}",
                                      user=model.username, photos=summary["photos"],
                                      videos=summary["videos"],
                                      avatar=i18n.tr("sí") if summary["avatar"] else i18n.tr("no")))
                    warn_missing_posts(
                        missing_warned, key, model.username,
                        await asyncio.to_thread(
                            model_posts_summary, state, key, output_dir,
                        ),
                    )
                elif summary.get("msg"):
                    print(i18n.tr("[i] Posts de {user}: {msg}", user=model.username, msg=summary["msg"]))
                if pacing > 0:
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=pacing)
                    except asyncio.TimeoutError:
                        pass
                continue
        except Exception as exc:
            print(i18n.tr("[!] Posts: error en la revisión automática: {exc}", exc=exc))
        if poll_interval > 0:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
            except asyncio.TimeoutError:
                pass
