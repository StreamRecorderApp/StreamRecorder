"""Perfil público de cada modelo (para su ficha en la app).

Se usa lo que la propia plataforma publica en el perfil de la modelo: nombre visible, nombre real y
fecha de nacimiento (si la plataforma los muestra en su ficha pública), foto, descripción, idiomas,
intereses/servicios, seguidores, edad (si no la oculta), zona que indica, enlaces que escribe en su
descripción o lista de deseos, datos físicos, foto/vídeos públicos del perfil y estado. Nunca se
accede a contenido privado o de pago.

Si la modelo está en tu lista en otra plataforma con el mismo nombre y esta no tiene foto, se
aprovecha la de la otra (se indica de dónde viene).

Todo se pide solo al abrir la ficha (y al pulsar actualizar) y se guarda en caché unos días
(carpeta «profiles» de los datos), para no añadir carga: Chaturbate limita las peticiones (429) y
va por el mismo freno que el resto.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import html
import json
import os
import re
import shutil
import threading
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from core.i18n import tr
from core.url_safety import UnsafeRemoteUrl, safe_aiohttp_get, safe_remote_url
from platforms.base import RateLimited

CACHE_DIR = Path("profiles")  # relativa a la carpeta de datos (el motor trabaja allí)
MEDIA_DIR = CACHE_DIR / "media"
TTL_SECONDS = 3 * 86400
PROFILE_SCHEMA = 4  # 4: media de Stripchat desde posts públicos con enlace (3: galería pública)
MAX_TAG_LEN = 30
VALID_USER = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
VALID_MEDIA_ID = re.compile(r"^[a-f0-9]{8,40}$")
_locks: dict[str, asyncio.Lock] = {}
_LOCK_USERS: dict[str, int] = {}
LOCKS_MAX = 512


@contextlib.asynccontextmanager
async def _profile_lock(key: str):
    """Lock por modelo con contador de usuarios; se borra en cuanto nadie lo espera."""
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    _LOCK_USERS[key] = _LOCK_USERS.get(key, 0) + 1
    try:
        async with lock:
            yield
    finally:
        left = _LOCK_USERS.get(key, 1) - 1
        if left <= 0:
            _LOCK_USERS.pop(key, None)
            if _locks.get(key) is lock:
                _locks.pop(key, None)
        else:
            _LOCK_USERS[key] = left
        if len(_locks) > LOCKS_MAX:
            for old_key, old_lock in list(_locks.items()):
                if not old_lock.locked() and _LOCK_USERS.get(old_key, 0) <= 0:
                    _locks.pop(old_key, None)

PLATFORM_LABELS = {"chaturbate": "Chaturbate", "stripchat": "Stripchat", "amateurtv": "AmateurTV"}
PLATFORM_ALIASES = {"amateur": "amateurtv", "es.amateur": "amateurtv"}

LANG_NAMES = {
    "en": "inglés", "es": "español", "it": "italiano", "fr": "francés", "de": "alemán", "pt": "portugués",
    "ru": "ruso", "uk": "ucraniano", "pl": "polaco", "ro": "rumano", "nl": "neerlandés", "cs": "checo",
    "hu": "húngaro", "tr": "turco", "ja": "japonés", "ko": "coreano", "zh": "chino", "ar": "árabe",
    "he": "hebreo", "sv": "sueco", "no": "noruego", "da": "danés", "fi": "finés", "el": "griego",
    "bg": "búlgaro", "sr": "serbio", "hr": "croata", "sk": "eslovaco", "lt": "lituano", "lv": "letón",
    "et": "estonio", "th": "tailandés", "vi": "vietnamita", "id": "indonesio", "tl": "tagalo", "hi": "hindi",
}

SEARCH_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _key(platform: str, user: str) -> str:
    return f"{platform.lower()}__{user.lower()}"


def _paths(platform: str, user: str) -> tuple[Path, Path]:
    k = _key(platform, user)
    return CACHE_DIR / f"{k}.json", CACHE_DIR / f"{k}.img"


def _media_dir(platform: str, user: str) -> Path:
    return MEDIA_DIR / _key(platform, user)


def media_file(platform: str, user: str, mid: str, video: bool = False) -> Path | None:
    plat = PLATFORM_ALIASES.get(str(platform or "").lower(), str(platform or "").lower())
    if (plat not in PLATFORM_LABELS or not VALID_USER.match(user or "")
            or not VALID_MEDIA_ID.match(mid or "")):
        return None
    p = _media_dir(plat, user) / f"{mid}{'.mp4' if video else '.img'}"
    return p if p.exists() and p.stat().st_size > 0 else None


def profile_media_file(platform: str, user: str, mid: str, video: bool = False) -> Path | None:
    """Archivo de media del perfil actual: debe estar en su manifiesto cacheado."""
    plat = PLATFORM_ALIASES.get(str(platform or "").lower(), str(platform or "").lower())
    prof = cached(plat, user)
    if not isinstance(prof, dict) or not prof.get("ok"):
        return None
    if int(prof.get("schema") or 0) != PROFILE_SCHEMA:
        return None
    entry = next((m for m in prof.get("media") or []
                  if isinstance(m, dict) and str(m.get("id")) == str(mid)), None)
    if entry is None:
        return None
    if video and not entry.get("video"):
        return None
    return media_file(plat, user, mid, video=video)


def media_mime(path: Path) -> str:
    """Tipo real del archivo guardado: vídeo MP4 o imagen (JPEG/PNG/WebP...)."""
    return "video/mp4" if Path(path).suffix.lower() == ".mp4" else image_mime(Path(path))


_PROFILE_CACHE: dict[str, tuple[tuple[int, int], dict]] = {}
_PROFILE_CACHE_LOCK = threading.Lock()
_PROFILE_CACHE_MAX = 2048


def _invalidate_profile_cache(path: Path) -> None:
    with _PROFILE_CACHE_LOCK:
        _PROFILE_CACHE.pop(str(path), None)


def cached(platform: str, user: str) -> dict | None:
    """Perfil guardado en disco. Se cachea por ruta y huella del archivo (mtime/tamaño)
    porque media_loop recorre la lista entera de modelos en cada escaneo."""
    jp, _ = _paths(platform, user)
    key = str(jp)
    try:
        st = jp.stat()
    except OSError:
        with _PROFILE_CACHE_LOCK:
            _PROFILE_CACHE.pop(key, None)
        return None
    sig = (st.st_mtime_ns, st.st_size)
    with _PROFILE_CACHE_LOCK:
        hit = _PROFILE_CACHE.get(key)
        if hit and hit[0] == sig:
            return dict(hit[1])
    try:
        data = json.loads(jp.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    with _PROFILE_CACHE_LOCK:
        if key not in _PROFILE_CACHE and len(_PROFILE_CACHE) >= _PROFILE_CACHE_MAX:
            _PROFILE_CACHE.pop(next(iter(_PROFILE_CACHE), None), None)
        _PROFILE_CACHE[key] = (sig, data)
    return dict(data)


def avatar_file(platform: str, user: str) -> Path | None:
    _, ip = _paths(platform, user)
    return ip if ip.exists() and ip.stat().st_size > 0 else None


# Imágenes genéricas que el CDN de Chaturbate sirve cuando la modelo no tiene foto propia.
# Se comparan por contenido: el nombre del archivo es válido, pero no es una foto real.
_GENERIC_AVATAR_SHA256 = {
    "bd1e7963d2d705590db5bb5a1b5842cc6d2154508229a70b8bcbb62daa0f17bf",
    "3f3140a6f9a28b03915d7d3d161c0c1103eba71a102ec443a2e09261699cc481",
}
AVATAR_CHECK_MAX = 1024
_AVATAR_CHECK: dict[str, tuple[int, int, bool]] = {}
_AVATAR_CHECK_LOCK = threading.Lock()


def avatar_is_generic(platform: str, user: str) -> bool:
    """True si la foto guardada es una de las imágenes genéricas de la plataforma."""
    f = avatar_file(platform, user)
    if f is None:
        return False
    try:
        st = f.stat()
        key = str(f.resolve())
        with _AVATAR_CHECK_LOCK:
            hit = _AVATAR_CHECK.get(key)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
        result = hashlib.sha256(f.read_bytes()).hexdigest() in _GENERIC_AVATAR_SHA256
        with _AVATAR_CHECK_LOCK:
            if key not in _AVATAR_CHECK and len(_AVATAR_CHECK) >= AVATAR_CHECK_MAX:
                _AVATAR_CHECK.pop(next(iter(_AVATAR_CHECK), None), None)
            _AVATAR_CHECK[key] = (st.st_mtime_ns, st.st_size, result)
        return result
    except OSError:
        return False


_AVATAR_KEYS_CACHE: dict[str, tuple[float, list[str]]] = {}
_AVATAR_KEYS_TTL = 5.0


def avatar_keys() -> list[str]:
    """Modelos con foto guardada, como 'plataforma::usuario'."""
    try:
        dir_key = str(CACHE_DIR.resolve())
    except OSError:
        dir_key = str(CACHE_DIR)
    now = time.monotonic()
    with _AVATAR_CHECK_LOCK:
        hit = _AVATAR_KEYS_CACHE.get(dir_key)
        if hit and now - hit[0] < _AVATAR_KEYS_TTL:
            return list(hit[1])
    if not CACHE_DIR.exists():
        return []
    out: set[str] = set()
    try:
        with os.scandir(CACHE_DIR) as entries:
            for entry in entries:
                name = entry.name
                if not name.endswith(".img") or "__" not in name:
                    continue
                try:
                    if not entry.is_file() or entry.stat().st_size <= 0:
                        continue
                except OSError:
                    continue
                plat, user = name[:-4].split("__", 1)
                if plat and user:
                    out.add(f"{plat}::{user}")
    except OSError:
        return []
    result = sorted(out)
    with _AVATAR_CHECK_LOCK:
        if len(_AVATAR_KEYS_CACHE) > 32:
            _AVATAR_KEYS_CACHE.clear()
        _AVATAR_KEYS_CACHE[dir_key] = (now, result)
    return list(result)


class _Text(HTMLParser):
    """Pasa el «sobre mí» (HTML) a texto plano."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("br", "p", "div", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _plain(text: str | None, limit: int = 2000) -> str:
    if not text:
        return ""
    p = _Text()
    try:
        p.feed(text)
        out = "".join(p.parts)
    except Exception:
        out = re.sub(r"<[^>]+>", " ", text)
    out = html.unescape(out)
    out = re.sub(r"[ \t\r\f\v]+", " ", out)
    out = re.sub(r"\n\s*\n+", "\n\n", out).strip()
    return out[:limit]


_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)


def _links(*texts: str | None) -> list[str]:
    """Enlaces que la modelo escribe en su texto (redes sociales, lista de deseos...)."""
    out: list[str] = []
    for text in texts:
        for raw in _URL_RE.findall(_plain(text or "")):
            url = raw.rstrip(".,;:!?")
            if url not in out:
                out.append(url)
    return out[:10]


def _uniq(items) -> list[str]:
    out: list[str] = []
    for item in items:
        s = str(item or "").strip()
        if s and s not in out:
            out.append(s)
    return out


def _extras(*items: tuple[str, object]) -> list[dict]:
    """Datos públicos de la ficha como [{key, value}], sin los vacíos."""
    out = []
    for key, value in items:
        text = str(value or "").strip()
        if text:
            out.append({"key": key, "value": text[:600]})
    return out


def _http_url(value: object) -> str:
    s = str(value or "").strip()
    if s.startswith("http://") or s.startswith("https://"):
        return s
    return ""


def _clean_text(value: object, limit: int = 140) -> str:
    return re.sub(r"\s+", " ", html.unescape(str(value or ""))).strip()[:limit]


def _int_or_none(value: object) -> int | None:
    try:
        n = int(value)  # type: ignore[arg-type]
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def _humanize_enum(value: object) -> str:
    """Convierte códigos públicos de Stripchat (bodyTypeCurvy, doTwerk...) en texto legible."""
    text = str(value or "").strip()
    if not text:
        return ""
    # Algunos valores ya son texto libre con espacios o precios: se dejan tal cual.
    if any(ch in text for ch in " /()[]"):
        return text
    for prefix in (
        "broadcastGender", "contestGender", "interestedIn", "bodyType", "hairColor", "eyeColor",
        "specifics", "subculture", "ethnicity", "gender",
    ):
        if text.startswith(prefix) and len(text) > len(prefix) and text[len(prefix)].isupper():
            text = text[len(prefix):]
            break
    if text.startswith("do") and len(text) > 2 and text[2].isupper():
        text = text[2:]
    if "_" in text or "-" in text:
        text = text.replace("_", " ").replace("-", " ").strip()
    elif re.match(r"^[a-z][A-Za-z0-9]*$", text):
        text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
        text = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", text)
    words = []
    for w in text.split():
        if w.isupper() and len(w) > 1:
            words.append(w)
        elif w.lower() in ("p2p",):
            words.append("P2P")
        else:
            words.append(w[:1].upper() + w[1:])
    return " ".join(words)


def _enum_list(value: object) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        raw = [p.strip() for p in value.split(",") if p.strip()]
    elif isinstance(value, (list, tuple, set)):
        raw = [str(x).strip() for x in value if str(x or "").strip()]
    else:
        raw = [str(value)]
    out = []
    for item in raw:
        val = _humanize_enum(item)
        if val and val not in out:
            out.append(val)
    return out


def _joined_enum(value: object, limit: int = 40) -> str:
    """Lista de códigos públicos en texto legible, con tope para no llenar la ficha."""
    items = _enum_list(value)
    text = ", ".join(items[:limit])
    if len(items) > limit:
        text += f" (+{len(items) - limit})"
    return text


def _social_links(value: object) -> list[str]:
    out: list[str] = []
    if isinstance(value, str):
        out.extend(_links(value))
    elif isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, str):
                out.extend(_links(item))
            elif isinstance(item, dict):
                for key in ("url", "link", "href", "value", "profile_url"):
                    if _http_url(item.get(key)):
                        out.append(_http_url(item.get(key)))
                        break
    return _uniq(out)


class _Meta(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "meta":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
        content = a.get("content")
        if key and content is not None and key not in self.tags:
            self.tags[key] = html.unescape(content).strip()


def _meta_tags(text: str) -> dict[str, str]:
    out = _Meta()
    try:
        out.feed(text or "")
    except Exception:
        pass
    return out.tags


def _page_avatar(page_html: str) -> str:
    """Foto de la ficha pública de la sala (og/twitter), sin el logo genérico del sitio."""
    meta = _meta_tags(page_html) if page_html else {}
    url = _http_url(meta.get("twitter:image") or meta.get("og:image"))
    return "" if not url or "logo-og" in url else url


def _parse_chaturbate(d: dict, user: str) -> dict:
    if not isinstance(d, dict):
        return {"ok": False, "msg": "Chaturbate no devolvó el perfil."}
    langs = [x.strip() for x in str(d.get("languages") or "").split(",") if x.strip()]
    age = d.get("display_age")
    room_status = str(d.get("room_status") or "").strip()
    room_status_label = {
        "offline": "Sin directo", "public": "En público", "private": "En privado",
        "hidden": "Oculto", "away": "Ausente", "password_protected": "Con contraseña",
        "ticket_show": "Show de pago", "group": "En grupo",
    }.get(room_status.lower(), room_status)
    links = _uniq(_links(d.get("about_me"), d.get("wish_list")) + _social_links(d.get("social_medias")))[:10]
    fanclub = ""
    if d.get("performer_has_fanclub"):
        cost = _int_or_none(d.get("fan_club_cost"))
        fanclub = f"Sí ({cost} tokens)" if cost else "Sí"
    media_sources = []
    for item in d.get("photo_sets") or []:
        if not isinstance(item, dict):
            continue
        # Solo portadas públicas y gratuitas; los álbumes de pago o de club de fans no se tocan.
        if item.get("fan_club_only") or _int_or_none(item.get("tokens")):
            continue
        cover = _http_url(item.get("cover_url"))
        if not cover:
            continue
        kind = "video" if item.get("is_video") or _int_or_none(item.get("num_videos")) else "photo"
        count = _int_or_none(item.get("photo_count")) if kind == "photo" else _int_or_none(item.get("num_videos"))
        title = _clean_text(item.get("name") or ("Vídeo público" if kind == "video" else "Fotos públicas"), 100)
        if count and count > 1:
            title = f"{title} ({count})"
        media_sources.append({
            "kind": kind, "title": title, "url": cover,
            "set_id": item.get("id"),
            "source": f"https://chaturbate.com/{user}/",
        })
    real_name = _clean_text(d.get("real_name"), 120) or None
    birth_date = _clean_text(d.get("display_birthday") or d.get("birthday") or d.get("birth_date"), 60) or None
    return {
        "ok": True,
        "display_name": None,
        "real_name": real_name,
        "birth_date": birth_date,
        "about": _plain(d.get("about_me")),
        "languages": langs,
        "interests": [str(x) for x in (d.get("interested_in") or []) if str(x).strip()][:12],
        "interests_label": "Le interesan",
        "interests_label_key": "model.interestedIn",
        "followers": d.get("follower_count"),
        "age": age if isinstance(age, int) and age > 0 else None,
        "location": (d.get("location") or "").strip() or None,
        "status_text": None,
        "last_broadcast": d.get("last_broadcast"),
        "is_live": bool(room_status and room_status.lower() != "offline"),
        "room_url": f"https://chaturbate.com/{user}/",
        "avatar_url": f"https://thumb.live.mmcdn.com/ri/{user}.jpg",
        "links": links,
        "wishlist": _plain(d.get("wish_list"), 600) or None,
        "extra": _extras(
            ("gender", d.get("sex")),
            ("subgender", d.get("subgender")),
            ("interested", ", ".join(str(x) for x in (d.get("interested_in") or []) if str(x).strip())),
            ("body", d.get("body_type")),
            ("body_decorations", d.get("body_decorations")),
            ("smoke_drink", d.get("smoke_drink")),
            ("fanclub", fanclub),
            ("room_status", room_status_label),
            ("last_seen", d.get("time_since_last_broadcast")),
        ),
        "_media_sources": media_sources,
    }


async def _chaturbate(conn, user: str) -> dict:
    api_url = f"https://chaturbate.com/api/biocontext/{user}/"
    page_url = f"https://chaturbate.com/{user}/"
    # La ficha solo se pide si hace falta la foto: la API no la trae y el CDN devuelve una
    # imagen genérica cuando la modelo no tiene una propia.
    need_page = not avatar_file("chaturbate", user) or avatar_is_generic("chaturbate", user)

    async def fetch_page() -> str:
        if not need_page:
            return ""
        headers = {
            "User-Agent": conn.headers.get("User-Agent", "Mozilla/5.0"),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": conn.headers.get("Accept-Language", "en-US,en;q=0.9"),
            "Referer": "https://chaturbate.com/",
        }
        try:
            # Esta página no pasaba por el freno del host y competía con la vigilancia.
            from platforms.base import _HostThrottle
            await _HostThrottle.wait("chaturbate.com/page", 4.0)
            async with safe_aiohttp_get(
                conn.session, page_url, validate=safe_remote_url, headers=headers, timeout=20,
            ) as resp:
                return await resp.text(errors="ignore") if resp.status == 200 else ""
        except Exception:
            return ""

    api_res, page_html = await asyncio.gather(
        conn._api_get_json(api_url), fetch_page(), return_exceptions=True)
    if isinstance(api_res, Exception):
        raise api_res
    status, d = api_res
    if status == 404:
        return {"ok": False, "msg": "Chaturbate no encuentra esa sala."}
    if status != 200 or not isinstance(d, dict):
        return {"ok": False, "msg": f"Chaturbate no devolvió el perfil (HTTP {status})."}
    prof = _parse_chaturbate(d, user)
    page_avatar = _page_avatar(page_html) if isinstance(page_html, str) else ""
    if prof.get("ok") and page_avatar:
        prof["avatar_url"] = page_avatar
    return prof


def _stripchat_media_sources(state: dict, model: dict, username: str) -> list[dict]:
    """Vídeos públicos del estado del perfil, con enlace a su post (/videos/<id>).

    La vista previa de la cámara (previewUrl) no es un post de la galería pública: puede
    ser una captura archivada que no aparece en la web y no se sirve como media.
    """
    uid = model.get("id")
    raw: list = []
    try:
        by_user = (state.get("videos") or {}).get("videos") or {}
        if isinstance(by_user, dict):
            entries = by_user.get(uid) or by_user.get(str(uid)) or []
            if isinstance(entries, list):
                raw.extend(entries)
        gp = (state.get("galleryPage") or {}).get("videos") or {}
        items = gp.get("items") if isinstance(gp, dict) else None
        if isinstance(items, list):
            raw.extend(items)
    except Exception:
        raw = []
    out: list[dict] = []
    seen: set[str] = set()
    for video in raw:
        if not isinstance(video, dict):
            continue
        if video.get("isDeleted") or video.get("isHidden") or video.get("fan_club_only"):
            continue
        if _int_or_none(video.get("tokens")) or _int_or_none(video.get("cost")):
            continue
        mode = str(video.get("accessMode") or "").strip().lower()
        if mode:
            if mode != "free":
                continue
        elif video.get("minFanClubTier"):
            continue
        status = str(video.get("status") or "").strip().lower()
        if status and status not in ("ready", "approved", "published", "public"):
            continue
        vid = video.get("id")
        cover = _http_url(video.get("coverUrl") or video.get("fullCoverUrl")
                          or video.get("microCoverUrl"))
        if vid is None or not cover or str(vid) in seen:
            continue
        seen.add(str(vid))
        out.append({
            "kind": "video",
            "title": _clean_text(video.get("title") or "Vídeo", 100),
            "url": cover,
            "source": f"https://stripchat.com/{username}/videos/{vid}",
            "media_key": f"video:{vid}",
        })
        if len(out) >= 12:
            break
    return out


def _parse_stripchat(state: dict, user: str) -> dict:
    try:
        view = state["viewCam"]
        mo = view["model"]
    except Exception:
        return {"ok": False, "msg": "No se pudo leer el perfil de Stripchat."}
    if not isinstance(view, dict) or not isinstance(mo, dict) or not mo:
        return {"ok": False, "msg": "Stripchat no encuentra a esa modelo."}
    country = (mo.get("country") or "").strip()
    city = (mo.get("city") or "").strip()
    location = ", ".join(x for x in (city, country.upper() if len(country) == 2 else country) if x) or None
    age = mo.get("age")
    langs = [LANG_NAMES.get(str(c).lower(), str(c).upper()) for c in (mo.get("languages") or [])]
    interests = _uniq([str(x).replace("-", " ") for x in (mo.get("interests") or []) if str(x).strip()])[:24]
    tag_aliases = _uniq([_clean_text(x, 40) for x in (view.get("lastTagsAliases") or []) if _clean_text(x, 40)])
    topic = _plain(view.get("topic"), 300)
    rating = mo.get("ratingPrivate")
    rating_users = _int_or_none(mo.get("ratingPrivateUsers"))
    rating_text = ""
    if isinstance(rating, (int, float)) and rating > 0:
        rating_text = f"{float(rating):.2f}/5" + (f" ({rating_users})" if rating_users else "")
    private_rate = ""
    rate = mo.get("privateRate")
    minimum = mo.get("privateMinimum")
    if isinstance(rate, (int, float)) and rate > 0:
        private_rate = f"{rate:g} tks/min" + (f" (mín. {minimum:g})" if isinstance(minimum, (int, float)) and minimum > 0 else "")
    rate_bits = []
    for label, key, unit in (
        ("P2P", "p2pRate", " tks/min"), ("Spy", "spyRate", " tks/min"),
        ("Group", "groupRate", ""), ("Ticket", "ticketRate", ""),
        ("Public recordings", "publicRecordingsRate", " tks"),
    ):
        val = mo.get(key)
        if isinstance(val, (int, float)) and val > 0:
            rate_bits.append(f"{label} {val:g}{unit}")
    other_rates = ", ".join(rate_bits)
    camera = ", ".join(x for x in ("HD" if mo.get("isHd") else "", "VR" if mo.get("isVr") else "",
                                   "Studio" if mo.get("isStudio") else "") if x)
    username = str(mo.get("username") or user)
    room_url = f"https://stripchat.com/{username}"
    media_sources = _stripchat_media_sources(state, mo, username)
    wishlist_raw = mo.get("amazonWishlist")
    gender = _humanize_enum(mo.get("contestGender") or mo.get("gender") or mo.get("broadcastGender"))
    broadcast_type = _humanize_enum(mo.get("broadcastGender"))
    if broadcast_type.lower() == gender.lower():
        broadcast_type = ""
    real_name = _clean_text(mo.get("realName") or mo.get("real_name"), 120) or None
    birth_date = _clean_text(mo.get("birthDate") or mo.get("birthday") or mo.get("birth_date"), 60) or None
    return {
        "ok": True,
        "display_name": (mo.get("name") or "").strip() or None,
        "real_name": real_name,
        "birth_date": birth_date,
        "about": _plain(mo.get("description")),
        "languages": langs,
        "interests": interests,
        "interests_label": "Intereses",
        "interests_label_key": "model.interests",
        "followers": mo.get("favoritedCount"),
        "age": age if isinstance(age, int) and age > 0 and not mo.get("isAgeHidden") else None,
        "location": location,
        "status_text": topic or _plain(mo.get("offlineStatus"), 300) or None,
        "last_broadcast": None,
        "is_live": bool(mo.get("isLive") or mo.get("isOnline")),
        "room_url": room_url,
        "avatar_url": _http_url(mo.get("avatarUrlThumb")) or _http_url(mo.get("avatarUrl")) or None,
        "links": _links(mo.get("description"), wishlist_raw),
        "wishlist": _plain(wishlist_raw, 600) or None,
        "extra": _extras(
            ("gender", gender),
            ("broadcast_type", broadcast_type),
            ("interested", _joined_enum(mo.get("interestedIn"), 10)),
            ("body", _humanize_enum(mo.get("bodyType"))),
            ("hair", _humanize_enum(mo.get("hairColor"))),
            ("eyes", _humanize_enum(mo.get("eyeColor"))),
            ("ethnicity", _humanize_enum(mo.get("ethnicity"))),
            ("subculture", _humanize_enum(mo.get("subculture"))),
            ("specifics", _joined_enum(mo.get("specifics"), 20)),
            ("tags", ", ".join(tag_aliases[:40])),
            ("public_activities", _joined_enum(mo.get("publicActivities"), 40)),
            ("private_activities", _joined_enum(mo.get("privateActivities"), 40)),
            ("exclusive_activities", _joined_enum(mo.get("exclusivePrivateActivities"), 40)),
            ("rating", rating_text),
            ("private_rate", private_rate),
            ("other_rates", other_rates),
            ("camera", camera),
            ("pornstar", "Sí" if mo.get("isPornStar") else ""),
        ),
        "_media_sources": media_sources,
    }


async def _stripchat(conn, user: str) -> dict:
    headers = {
        "User-Agent": conn.headers.get("User-Agent", "Mozilla/5.0"),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        "Referer": "https://es.stripchat.com/",
    }
    from platforms.base import _HostThrottle
    await _HostThrottle.wait("es.stripchat.com", 0.4, priority=0)
    async with safe_aiohttp_get(
        conn.session, f"https://es.stripchat.com/{user}", validate=safe_remote_url,
        headers=headers, timeout=20,
    ) as resp:
        if resp.status == 404:
            return {"ok": False, "msg": "Stripchat no encuentra a esa modelo."}
        if resp.status != 200:
            return {"ok": False, "msg": f"Stripchat no devolvió el perfil (HTTP {resp.status})."}
        text = await resp.text(errors="ignore")
    m = re.search(r"window\.__PRELOADED_STATE__\s*=\s*", text)
    if not m:
        return {"ok": False, "msg": "No se encontró el perfil en la página de Stripchat."}
    try:
        state, _ = json.JSONDecoder().raw_decode(text[m.end():])
    except Exception:
        return {"ok": False, "msg": "No se pudo leer el perfil de Stripchat."}
    return _parse_stripchat(state, user)


def _parse_amateur(d: dict, user: str, page_html: str = "") -> dict:
    d = d if isinstance(d, dict) else {}
    meta = _meta_tags(page_html) if page_html else {}
    user_info = d.get("user") if isinstance(d.get("user"), dict) else {}
    online = str(d.get("status") or "").lower() == "online" or bool(d.get("online"))
    img = d.get("img") if isinstance(d.get("img"), dict) else {}
    optimized = img.get("optimized") if isinstance(img.get("optimized"), dict) else {}
    raw_avatar = d.get("avatarUrl") or d.get("avatar") or d.get("imageURL")
    if isinstance(raw_avatar, dict):
        raw_avatar = (raw_avatar.get("large") or raw_avatar.get("big")
                      or raw_avatar.get("medium") or raw_avatar.get("small"))
    opt = d.get("optimized") if isinstance(d.get("optimized"), dict) else {}
    avatar = _http_url(
        raw_avatar or img.get("thumb") or optimized.get("thumb")
        or img.get("full") or optimized.get("full") or opt.get("avatar")
        or meta.get("og:image") or meta.get("twitter:image")
    )
    if not avatar and not d and not meta.get("og:image") and not meta.get("profile:username"):
        return {"ok": False, "msg": "AmateurTV no encuentra esa sala."}
    if not online and not d.get("img") and not avatar and not meta.get("og:image") and not meta.get("profile:username"):
        return {"ok": False, "msg": "AmateurTV no encuentra esa sala."}

    interests: list[str] = []
    for key in ("normalPrivateSkills", "exclusivePrivateSkills", "publicSkills", "skills",
                "allNormalPrivateSkillsTranslated", "allExclusivePrivateSkillsTranslated",
                "likeTags", "tags", "categories"):
        val = d.get(key)
        if isinstance(val, (list, tuple)):
            for item in val:
                if isinstance(item, dict):
                    text = item.get("name") or item.get("label") or item.get("title") or ""
                else:
                    text = str(item or "")
                text = str(text).strip()
                if text and text not in interests:
                    interests.append(text)
    interests = interests[:12]

    langs: list[str] = []
    raw_langs = d.get("languages")
    if isinstance(raw_langs, str):
        raw_langs = [x.strip() for x in raw_langs.split(",") if x.strip()]
    if isinstance(raw_langs, (list, tuple)):
        aliases = {"spanish": "es", "english": "en", "italian": "it", "french": "fr",
                   "german": "de", "portuguese": "pt", "russian": "ru"}
        for code in raw_langs:
            c = str(code or "").strip()
            if not c:
                continue
            low = c.lower()
            langs.append(LANG_NAMES.get(aliases.get(low, low), c.title() if len(c) > 2 else c.upper()))

    country = str(d.get("country") or "").strip()
    city = str(d.get("city") or "").strip()
    region = str(d.get("region") or "").strip()
    location = ", ".join(x for x in (city or region, country.upper() if len(country) == 2 else country) if x) or None

    def _dim(val, unit: str) -> str:
        if isinstance(val, (int, float)) and val > 0:
            return f"{val:g} {unit}"
        if isinstance(val, str) and val.strip():
            return val.strip()
        return ""

    gender = meta.get("profile:gender") or d.get("gender") or d.get("broadcastGender") or ""
    if not gender:
        genre = user_info.get("genre")
        if isinstance(genre, dict):
            gender = {"W": "Mujer", "M": "Hombre", "T": "Trans", "C": "Pareja"}.get(
                str(genre.get("type") or "").upper(), "")
    topics = d.get("topic")
    if isinstance(topics, dict):
        topics = topics.get("text") or topics.get("gameName") or ""
    social = d.get("socialMediaLinks")
    social_text = " ".join(str(v) for v in social.values() if isinstance(v, str)) if isinstance(social, dict) else ""
    about = _plain(d.get("aboutMe") or d.get("about") or d.get("description") or d.get("biography"), 1200)
    links = _links(topics, d.get("aboutMe"), d.get("about"), d.get("description"),
                   d.get("wishList") or d.get("wishlist"), social_text)
    followers = None
    for key in ("followers", "followersCount", "numFollowers", "follower_count", "followersNumber"):
        val = d.get(key)
        if isinstance(val, int) and val >= 0:
            followers = val
            break
    display_name = str(d.get("name") or d.get("displayName") or d.get("nick")
                       or user_info.get("username") or "").strip() or None
    if not display_name and meta.get("og:title"):
        title = meta["og:title"]
        if user.lower() in title.lower():
            candidate = title.split(" - ")[0].strip()
            if candidate and candidate.lower() != user.lower() and len(candidate) <= 60:
                display_name = candidate
    real_name = _clean_text(d.get("realName") or d.get("real_name"), 120) or None
    birth_date = _clean_text(d.get("birthDate") or d.get("birthday") or d.get("birth_date"), 60) or None
    age_raw = d.get("age")
    if age_raw is None:
        ages = user_info.get("age")
        age_raw = ages[0] if isinstance(ages, (list, tuple)) and ages else ages
    return {
        "ok": True,
        "display_name": display_name,
        "real_name": real_name,
        "birth_date": birth_date,
        "about": about,
        "languages": langs,
        "interests": interests,
        "interests_label": "Lo que ofrece",
        "interests_label_key": "model.offers",
        "followers": followers,
        "age": _int_or_none(age_raw),
        "location": location,
        "status_text": _plain(topics, 300) or None,
        "last_broadcast": d.get("lastBroadcast") or None,
        "is_live": online and d.get("isPublic") is not False,
        "room_url": f"https://www.amateur.tv/{user}",
        "avatar_url": avatar or None,
        "links": links,
        "wishlist": _plain(d.get("wishList") or d.get("wishlist"), 600) or None,
        "extra": _extras(
            ("gender", _humanize_enum(gender)),
            ("height", _dim(d.get("height"), "cm")),
            ("weight", _dim(d.get("weight"), "kg")),
            ("body", _humanize_enum(d.get("bodyType") or d.get("body"))),
            ("hair", _humanize_enum(d.get("hairColor") or d.get("hair"))),
            ("eyes", _humanize_enum(d.get("eyeColor") or d.get("eyes"))),
            ("ethnicity", _humanize_enum(d.get("ethnicity"))),
        ),
        "_media_sources": [],
    }


async def _browser_fallback(conn, url: str, headers: dict, timeout: int = 20):
    """GET con huella de navegador si el conector la ofrece (Cloudflare puede dar 403)."""
    fetch = getattr(conn, "_browser_fetch", None)
    if not callable(fetch):
        return None
    try:
        return await fetch(url, headers=headers, timeout=timeout)
    except Exception:
        return None


async def _amateur(conn, user: str) -> dict:
    """Perfil público de AmateurTV: ficha cacheada, API del show y metadatos de su página."""
    page_url = f"https://www.amateur.tv/{user}"
    api_url = f"https://www.amateur.tv/v3/readmodel/show/{user}/es"
    cache_url = f"https://www.amateur.tv/v3/readmodel/cache/show/{user}/es"
    ua = conn.headers.get("User-Agent", "Mozilla/5.0")
    page_headers = {
        "User-Agent": ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": conn.headers.get("Accept-Language", "es-ES,es;q=0.9"),
        "Referer": "https://www.amateur.tv/",
    }
    api_headers = {
        "User-Agent": ua,
        "Accept": "application/json, */*",
        "Accept-Language": conn.headers.get("Accept-Language", "es-ES,es;q=0.9"),
        "Referer": page_url,
    }

    async def fetch_page():
        status: int | None = None
        try:
            async with safe_aiohttp_get(
                conn.session, page_url, validate=safe_remote_url,
                headers=page_headers, timeout=20,
            ) as resp:
                status = resp.status
                if status == 200:
                    return status, await resp.text(errors="ignore")
        except UnsafeRemoteUrl:
            return None, ""
        except Exception:
            status = None
        if status is None or status in (403, 429, 503):
            fetched = await _browser_fallback(conn, page_url, page_headers, 20)
            if fetched is not None:
                b_status, _, raw = fetched
                return b_status, raw.decode("utf-8", "ignore") if b_status == 200 else ""
        return status, ""

    async def fetch_json(url: str):
        status: int | None = None
        try:
            async with safe_aiohttp_get(
                conn.session, url, validate=safe_remote_url,
                headers=api_headers, timeout=20,
            ) as resp:
                status = resp.status
                if status == 200:
                    try:
                        d = await resp.json(content_type=None)
                        return 200, d if isinstance(d, dict) else {}
                    except Exception:
                        pass
        except UnsafeRemoteUrl:
            return None, {}
        except Exception:
            status = None
        if status is None or status in (403, 429, 503) or status == 200:
            fetched = await _browser_fallback(conn, url, api_headers, 20)
            if fetched is not None:
                b_status, _, raw = fetched
                if b_status == 200:
                    try:
                        d = json.loads(raw.decode("utf-8", "replace"))
                        return 200, d if isinstance(d, dict) else {}
                    except Exception:
                        return 200, {}
                return b_status, {}
        return status, {}

    page_res, api_res, cache_res = await asyncio.gather(
        fetch_page(), fetch_json(api_url), fetch_json(cache_url), return_exceptions=True)
    page_status, page_html = page_res if isinstance(page_res, tuple) else (None, "")
    api_status, api_data = api_res if isinstance(api_res, tuple) else (None, {})
    cache_status, cache_data = cache_res if isinstance(cache_res, tuple) else (None, {})
    statuses = [s for s in (page_status, api_status, cache_status) if s is not None]
    if not statuses:
        return {"ok": False, "msg": "AmateurTV no respondió (red o bloqueo)."}
    if statuses and all(s == 404 for s in statuses):
        return {"ok": False, "msg": "AmateurTV no encuentra esa sala."}
    if (not isinstance(page_res, tuple) and not isinstance(api_res, tuple)
            and not isinstance(cache_res, tuple)):
        raise page_res if isinstance(page_res, Exception) else (  # type: ignore[misc]
            api_res if isinstance(api_res, Exception) else cache_res)
    # La ficha cacheada trae foto y datos también cuando la modelo está desconectada.
    data = cache_data if isinstance(cache_data, dict) and cache_data else api_data
    prof = _parse_amateur(data, user, page_html)
    if not prof.get("ok"):
        if cache_status not in (None, 200) and api_status in (None, 404) and page_status in (None, 404):
            return {"ok": False, "msg": f"AmateurTV no devolvió el perfil (HTTP {cache_status})."}
        if api_status not in (None, 200) and page_status in (None, 404):
            return {"ok": False, "msg": f"AmateurTV no devolvió el perfil (HTTP {api_status})."}
        if page_status not in (None, 200) and api_status in (None, 404):
            return {"ok": False, "msg": f"AmateurTV no devolvió el perfil (HTTP {page_status})."}
    return prof


FETCHERS = {
    "chaturbate": _chaturbate,
    "stripchat": _stripchat,
    "amateurtv": _amateur,
    "amateur": _amateur,
}


def _image_mime_bytes(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _image_complete(data: bytes) -> bool:
    """True si la imagen está entera (un JPEG cortado no lo estaría)."""
    mime = _image_mime_bytes(data)
    if mime == "image/jpeg":
        return data.endswith(b"\xff\xd9")
    if mime == "image/png":
        return b"IEND" in data[-16:]
    if mime == "image/gif":
        return data.endswith(b";")
    return mime == "image/webp" and len(data) >= 16


_MEDIA_CHECK: dict[str, tuple[int, int, bool]] = {}


def _saved_image_ok(path: Path) -> bool:
    try:
        st = path.stat()
        key = str(path)
        hit = _MEDIA_CHECK.get(key)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
        ok = _image_complete(path.read_bytes())
        _MEDIA_CHECK[key] = (st.st_mtime_ns, st.st_size, ok)
        return ok
    except OSError:
        return False


def _saved_video_ok(path: Path) -> bool:
    try:
        st = path.stat()
        key = str(path)
        hit = _MEDIA_CHECK.get(key)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
        with path.open("rb") as fh:
            head = fh.read(32)
        ok = st.st_size > 0 and b"ftyp" in head
        _MEDIA_CHECK[key] = (st.st_mtime_ns, st.st_size, ok)
        return ok
    except OSError:
        return False


def media_wanted(platform: str, user: str, prof: dict | None) -> bool:
    """True si a este perfil le falta por descargar algo de su galería pública."""
    if not isinstance(prof, dict) or not prof.get("ok"):
        return True
    if int(prof.get("schema") or 0) < PROFILE_SCHEMA:
        return True
    if prof.get("media_pending") or prof.get("media_failed"):
        return True
    for m in prof.get("media") or []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        img = media_file(platform, user, str(m["id"]))
        if img is None or not _saved_image_ok(img):
            return True
        if m.get("video"):
            vid = media_file(platform, user, str(m["id"]), video=True)
            if vid is None or not _saved_video_ok(vid):
                return True
    return False


def image_mime(path: Path) -> str:
    """Tipo real de la foto guardada (la plataforma puede devolver JPEG o WebP)."""
    try:
        with path.open("rb") as fh:
            return _image_mime_bytes(fh.read(16)) or "image/jpeg"
    except Exception:
        return "image/jpeg"


async def _write_atomic_async(dest: Path, data: bytes, tmp: Path | None = None) -> bool:
    """Escribe en un hilo a temporal + rename, limpiando el temporal si falla o cancelan."""
    tmp = tmp if tmp is not None else dest.with_name(dest.name + ".part")

    def _write() -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        tmp.replace(dest)

    loop = asyncio.get_running_loop()
    fut = loop.run_in_executor(None, _write)
    try:
        await asyncio.shield(fut)
        return True
    except asyncio.CancelledError:
        try:
            await fut
        except Exception:
            pass
        try:
            await asyncio.to_thread(tmp.unlink, missing_ok=True)
        except OSError:
            pass
        raise
    except Exception:
        try:
            await asyncio.to_thread(tmp.unlink, missing_ok=True)
        except OSError:
            pass
        return False


async def _download_avatar(conn, url: str, dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".imgpart")
    try:
        async with safe_aiohttp_get(
            conn.session, url, validate=safe_remote_url,
            headers={"User-Agent": conn.headers.get("User-Agent", "Mozilla/5.0")}, timeout=20,
        ) as resp:
            if resp.status != 200:
                return
            data = bytearray()
            async for chunk in resp.content.iter_chunked(64 * 1024):
                data.extend(chunk)
                if len(data) >= 3 * 1024 * 1024:
                    return  # avatar razonable: no se descarga un cuerpo enorme
        # Algunos CDN sirven la imagen como application/octet-stream: manda la firma del archivo.
        if 0 < len(data) < 3 * 1024 * 1024 and _image_complete(bytes(data)):
            await _write_atomic_async(dest, bytes(data), tmp)
    except asyncio.CancelledError:
        try:
            await asyncio.to_thread(tmp.unlink, missing_ok=True)
        except OSError:
            pass
        raise
    except Exception:
        pass


# Tope compartido de vídeo (galería de perfiles y fallback de vídeo directo en posts).
MAX_VIDEO_BYTES = 800 * 1024 * 1024


async def _download_media(conn, url: str, dest: Path, referer: str = "") -> bool:
    if not _http_url(url):
        return False
    headers = {
        "User-Agent": SEARCH_UA,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    }
    if _http_url(referer):
        headers["Referer"] = referer
    try:
        async with safe_aiohttp_get(
            conn.session, url, validate=safe_remote_url, headers=headers, timeout=10
        ) as resp:
            if resp.status != 200:
                return False
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and not ctype.startswith("image/") and "octet-stream" not in ctype:
                return False
            buf = bytearray()
            async for chunk in resp.content.iter_chunked(256 * 1024):
                buf += chunk
                if len(buf) > 5 * 1024 * 1024:
                    return False
        data = bytes(buf)
        if not data or not _image_complete(data):
            return False
        return await _write_atomic_async(dest, data, dest.with_suffix(".part"))
    except asyncio.CancelledError:
        raise
    except Exception:
        return False


async def _write_chunk(fh, chunk: bytes) -> None:
    loop = asyncio.get_running_loop()
    fut = loop.run_in_executor(None, fh.write, chunk)
    try:
        await asyncio.shield(fut)
    except asyncio.CancelledError:
        try:
            await fut
        except Exception:
            pass
        raise


async def _download_video(conn, url: str, dest: Path, referer: str = "") -> bool:
    """Descarga un vídeo público de la galería (MP4) sin recodificarlo."""
    if not _http_url(url):
        return False
    headers = {"User-Agent": SEARCH_UA, "Accept": "video/mp4,video/*;q=0.9,*/*;q=0.8"}
    if _http_url(referer):
        headers["Referer"] = referer
    tmp = dest.with_suffix(".part")
    fh = None

    async def _close_and_cleanup() -> None:
        nonlocal fh
        if fh is not None:
            try:
                await asyncio.to_thread(fh.close)
            finally:
                fh = None
        try:
            await asyncio.to_thread(tmp.unlink, missing_ok=True)
        except OSError:
            pass

    try:
        async with safe_aiohttp_get(
            conn.session, url, validate=safe_remote_url, headers=headers, timeout=300
        ) as resp:
            if resp.status != 200:
                return False
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and not (ctype.startswith("video/") or "octet-stream" in ctype):
                return False
            await asyncio.to_thread(dest.parent.mkdir, parents=True, exist_ok=True)
            fh = await asyncio.to_thread(open, tmp, "wb")
            total = 0
            head = b""
            async for chunk in resp.content.iter_chunked(256 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_VIDEO_BYTES:
                    raise ValueError("vídeo demasiado grande")
                if len(head) < 32:
                    head += chunk[:32 - len(head)]
                await _write_chunk(fh, chunk)
        if fh is not None:
            await asyncio.to_thread(fh.close)
            fh = None
        if total <= 0 or b"ftyp" not in head:
            await _close_and_cleanup()
            return False
        await asyncio.to_thread(tmp.replace, dest)
        return True
    except asyncio.CancelledError:
        await _close_and_cleanup()
        raise
    except Exception:
        await _close_and_cleanup()
        return False


MAX_GALLERY_SETS = 8
EXPAND_MEDIA_TIMEOUT = 60.0


async def _expand_media_sources(conn, items: list[dict]) -> tuple[list[dict], int]:
    """Cambia un conjunto de la galería por sus URLs públicas completas (fotos o vídeo).

    Devuelve (elementos, conjuntos que fallaron de verdad al resolverse). Los conjuntos que
    se dejan sin expandir por el tope MAX_GALLERY_SETS o porque la plataforma devuelve una
    lista vacía no cuentan como fallo pendiente (antes bloqueaban el perfil para siempre).
    """
    resolver = getattr(conn, "photo_video_links", None)
    out: list[dict] = []
    resolved = 0
    failed = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        set_id = item.get("set_id")
        links: list[str] = []
        if set_id and callable(resolver) and resolved < MAX_GALLERY_SETS:
            resolved += 1
            ok = False
            for attempt in range(2):
                try:
                    links = await resolver(set_id)
                    ok = True
                    break
                except RateLimited:
                    raise
                except Exception:
                    links = []
                    if attempt == 0:
                        await asyncio.sleep(1.0)
            if not ok:
                failed += 1
        if not links:
            out.append(item)
            continue
        cover = _http_url(item.get("url"))
        for i, link in enumerate(links[:30]):
            entry = {**item, "url": link,
                     "media_key": f"{set_id}:{'video' if item.get('kind') == 'video' else i}"}
            if item.get("kind") == "video":
                entry["url"] = cover or link
                entry["video_url"] = link
            elif len(links) > 1:
                entry["title"] = f"{item.get('title') or 'Foto'} ({i + 1}/{len(links)})"
            out.append(entry)
        await asyncio.sleep(1.5)  # las galerías también cuentan para el límite de la plataforma
    return out, failed


async def _store_media(conn, platform: str, user: str, raw_items: list[dict], *,
                       origin: str, limit_per_kind: tuple[int, int],
                       out_failed: list[str] | None = None) -> list[dict]:
    """Descarga miniaturas/fotos públicas a la caché local y devuelve su manifiesto."""
    if not raw_items:
        return []
    selected: list[dict] = []
    counts = {"photo": 0, "video": 0}
    limits = {"photo": limit_per_kind[0], "video": limit_per_kind[1]}
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        kind = "video" if item.get("kind") == "video" else "photo"
        if counts[kind] >= limits[kind]:
            continue
        url = _http_url(item.get("image") or item.get("url") or item.get("thumb"))
        fallback = _http_url(item.get("thumb"))
        if fallback == url:
            fallback = ""
        if not url:
            url, fallback = fallback, ""
        if not url:
            continue
        source = _http_url(item.get("source"))
        title = _clean_text(item.get("title") or ("Vídeo" if kind == "video" else "Foto"), 100)
        seed = item.get("media_key") or f"{url}:{title}"
        mid = hashlib.sha1(f"{origin}:{seed}".encode("utf-8")).hexdigest()[:16]
        if mid in seen:
            continue
        seen.add(mid)
        counts[kind] += 1
        selected.append({
            "id": mid, "kind": kind, "title": title, "source": source,
            "origin": origin, "host": urlparse(source).netloc.lower() if source else "",
            "url": url, "fallback": fallback, "video_url": _http_url(item.get("video_url")),
            "referer": item.get("referer") or source,
        })
    if not selected:
        return []
    media_dir = _media_dir(platform, user)
    media_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(4)
    video_sem = asyncio.Semaphore(1)

    async def one(item: dict):
        dest = media_dir / f"{item['id']}.img"
        ok = _saved_image_ok(dest)
        if not ok:
            async with sem:
                ok = await _download_media(conn, item["url"], dest, item.get("referer", ""))
                if not ok and item.get("fallback"):
                    ok = await _download_media(conn, item["fallback"], dest, item.get("referer", ""))
                if not ok:
                    if out_failed is not None:
                        out_failed.append(str(item["id"]))
                    return None
        out = {
            "id": item["id"], "kind": item["kind"], "title": item["title"],
            "source": item["source"], "origin": item["origin"], "host": item["host"],
        }
        if item.get("video_url"):
            vdest = media_dir / f"{item['id']}.mp4"
            have = _saved_video_ok(vdest)
            if not have:
                async with video_sem:
                    have = await _download_video(conn, item["video_url"], vdest, item.get("referer", ""))
            if have:
                out["video"] = True
            elif out_failed is not None:
                out_failed.append(f"{item['id']}:video")
        return out

    results = await asyncio.gather(*(one(item) for item in selected))
    return [r for r in results if r]


def _cleanup_media(platform: str, user: str, keep_ids: set[str]) -> None:
    d = _media_dir(platform, user)
    if not d.exists():
        return
    for p in list(d.glob("*.img")) + list(d.glob("*.mp4")):
        if p.stem not in keep_ids:
            try:
                p.unlink()
            except OSError:
                pass


def _other_avatar(platform: str, user: str) -> tuple[str, Path] | None:
    """Foto ya guardada del mismo nombre en otra plataforma (si la sigues también allí)."""
    if not CACHE_DIR.exists():
        return None
    for p in sorted(CACHE_DIR.glob("*.img")):
        plat, _, u = p.stem.partition("__")
        if not u or u != user.lower() or plat == platform.lower():
            continue
        try:
            if p.stat().st_size > 0:
                return plat, p
        except OSError:
            continue
    return None


def _without_online(prof: dict) -> dict:
    """Quita restos de la antigua búsqueda en internet: la ficha solo muestra la plataforma."""
    if not isinstance(prof, dict):
        return prof
    out = {k: v for k, v in prof.items() if k not in ("online", "other_profiles")}
    if isinstance(out.get("media"), list):
        out["media"] = [m for m in out["media"] if isinstance(m, dict) and m.get("origin") != "online"]
    return out


def suggest_tags(prof: dict) -> list[str]:
    """Etiquetas cortas para la modelo a partir de su perfil público (nada privado)."""
    if not isinstance(prof, dict):
        return []
    out: list[str] = []

    def add(value: object) -> None:
        text = " ".join(str(value or "").split())[:MAX_TAG_LEN]
        if text and text.lower() not in {x.lower() for x in out}:
            out.append(text)

    for lang in (prof.get("languages") or [])[:3]:
        add(lang)
    loc = str(prof.get("location") or "").strip()
    if loc:
        add(loc.rsplit(",", 1)[-1].strip())
    for item in (prof.get("interests") or [])[:5]:
        add(item)
    for item in prof.get("extra") or []:
        if isinstance(item, dict) and item.get("key") in ("gender", "body", "hair"):
            add(item.get("value"))
    return out[:8]


async def _get_profile(connectors: dict, platform: str, user: str, refresh: bool = False) -> dict:
    """Perfil de la caché si es reciente; si no (o si se pide), lo descarga de la plataforma."""
    platform = str(platform or "").lower()
    platform = PLATFORM_ALIASES.get(platform, platform)
    if not VALID_USER.match(user or ""):
        return {"ok": False, "msg": "Nombre de usuario no válido."}
    if platform not in FETCHERS:
        return {"ok": False, "msg": "Esta plataforma no ofrece un perfil público que se pueda leer."}
    old = cached(platform, user)
    old_fresh = bool(old and old.get("schema") == PROFILE_SCHEMA
                     and time.time() - old.get("fetched_at", 0) < TTL_SECONDS)
    if old_fresh and not refresh:
        return {**_without_online(old), "cached": True}
    conn = connectors.get(platform)
    if conn is None:
        return {**_without_online(old), "cached": True, "stale": True} if old else {"ok": False, "msg": "El motor aún está arrancando."}
    started = time.time()
    async with _profile_lock(_key(platform, user)):
        again = cached(platform, user)
        # Solo se reutiliza si otra petición en paralelo acaba de escribir la caché mientras esperábamos
        # (con «Actualizar» se fuerza una descarga nueva aunque la caché tenga segundos).
        if (isinstance(again, dict) and again.get("schema") == PROFILE_SCHEMA
                and again.get("fetched_at", 0) >= started):
            return {**_without_online(again), "cached": True}
        try:
            prof = await asyncio.wait_for(FETCHERS[platform](conn, user), timeout=60)
        except Exception as e:  # incluye RateLimited (429) y cortes de red
            msg = "La plataforma está limitando las peticiones; se reintentará más tarde." if "429" in str(e) else f"No se pudo descargar el perfil ({type(e).__name__})."
            prof = {"ok": False, "msg": msg}
        if not prof.get("ok"):
            return ({**_without_online(old), "cached": True, "stale": True, "msg": prof.get("msg")}
                    if old else prof)
        raw_platform_media = prof.pop("_media_sources", []) or []
        try:
            raw_platform_media, failed_sets = await asyncio.wait_for(
                _expand_media_sources(conn, raw_platform_media),
                timeout=EXPAND_MEDIA_TIMEOUT,
            )
        except RateLimited:
            msg = "La plataforma está limitando las peticiones; se reintentará más tarde."
            return ({**_without_online(old), "cached": True, "stale": True, "msg": msg}
                    if old else {"ok": False, "msg": msg})
        except asyncio.TimeoutError:
            msg = "La galería pública tardó demasiado en responder; se reintentará más tarde."
            return ({**_without_online(old), "cached": True, "stale": True, "msg": msg}
                    if old else {"ok": False, "msg": msg})
        has_video = any(isinstance(m, dict) and m.get("video_url") for m in raw_platform_media)
        failed_media: list[str] = []
        store_failed = False
        try:
            media = await asyncio.wait_for(
                _store_media(conn, platform, user, raw_platform_media, origin="platform",
                             limit_per_kind=(30, 4), out_failed=failed_media),
                timeout=300 if has_video else 25,
            )
        except Exception:
            media = []
            store_failed = True
        prof["media"] = media
        prof["media_failed"] = sorted(set(failed_media))
        prof["media_pending"] = bool(failed_sets or failed_media or store_failed)
        prof["schema"] = PROFILE_SCHEMA
        prof["fetched_at"] = time.time()
        await asyncio.to_thread(CACHE_DIR.mkdir, parents=True, exist_ok=True)
        jp, ip = _paths(platform, user)
        if prof.get("avatar_url"):
            await _download_avatar(conn, prof["avatar_url"], ip)
        if await asyncio.to_thread(avatar_file, platform, user) is None:
            # Sin foto en esta plataforma: se usa la de otra donde la sigas con el mismo nombre
            other = await asyncio.to_thread(_other_avatar, platform, user)
            if other:
                other_platform, other_file = other
                try:
                    await asyncio.to_thread(shutil.copyfile, other_file, ip)
                    prof["avatar_from"] = other_platform
                except OSError:
                    pass
        await asyncio.to_thread(
            _cleanup_media, platform, user,
            {m["id"] for m in media if isinstance(m, dict) and m.get("id")})
        tmp = jp.with_suffix(".jsonpart")
        data = json.dumps(prof, ensure_ascii=False).encode("utf-8")
        await _write_atomic_async(jp, data, tmp)
        _invalidate_profile_cache(jp)
        return {**prof, "cached": False}


def _localize_profile(p: dict) -> dict:
    """Traduce al mostrarlo los textos fijos del perfil; la caché sigue guardando el original."""
    if not isinstance(p, dict):
        return p
    out = dict(p)
    if out.get("msg"):
        out["msg"] = tr(out["msg"])
    if out.get("interests_label"):
        out["interests_label"] = tr(out["interests_label"])
    if isinstance(out.get("languages"), list):
        out["languages"] = [tr(x) for x in out["languages"]]
    if isinstance(out.get("media"), list):
        out["media"] = [
            {**m, "title": tr(m["title"])} if isinstance(m, dict) and m.get("title") else m
            for m in out["media"]
        ]
    if isinstance(out.get("extra"), list):
        out["extra"] = [
            {**e, "value": tr(e["value"])} if isinstance(e, dict) and e.get("value") else e
            for e in out["extra"]
        ]
    return out


async def get_profile(connectors: dict, platform: str, user: str, refresh: bool = False) -> dict:
    """Perfil ya localizado al idioma en curso (la caché guarda el original)."""
    return _localize_profile(await _get_profile(connectors, platform, user, refresh))


async def ensure_avatar(connectors: dict, platform: str, user: str) -> bool:
    """Descarga la foto de perfil si falta (o es una imagen genérica). True si hay foto real."""
    platform = PLATFORM_ALIASES.get(str(platform or "").lower(), str(platform or "").lower())
    if not VALID_USER.match(user or ""):
        return False
    if avatar_file(platform, user) and not avatar_is_generic(platform, user):
        return True
    # Se fuerza la descarga: si no, una ficha guardada hace días (sin foto) no se reintenta
    # hasta que caduque la caché, aunque la modelo ya esté en directo.
    prof = await get_profile(connectors, platform, user, refresh=True)
    if avatar_file(platform, user) and not avatar_is_generic(platform, user):
        return True
    url = prof.get("avatar_url") if isinstance(prof, dict) else None
    conn = connectors.get(platform)
    if conn is None or not url:
        return False
    CACHE_DIR.mkdir(exist_ok=True)
    _, ip = _paths(platform, user)
    await _download_avatar(conn, url, ip)
    return avatar_file(platform, user) is not None and not avatar_is_generic(platform, user)
