"""Perfil público de cada modelo (para su ficha en la app).

Se usa lo que la propia plataforma publica en el perfil de la modelo: nombre visible, nombre real y
fecha de nacimiento (si la plataforma los muestra en su ficha pública), foto, descripción, idiomas,
intereses/servicios, seguidores, edad (si no la oculta), zona que indica, enlaces que escribe en su
descripción o lista de deseos, datos físicos, foto/vídeos públicos del perfil y estado. Nunca se
accede a contenido privado o de pago.

Además, si está activado el ajuste `profile_online_search`, al abrir la ficha se busca en internet
con el nombre de usuaria y la plataforma (Bing Images) para enseñar fotos/vídeos públicos y
enlaces con su origen, y se comprueba si la misma usuaria tiene perfil público en las otras
plataformas soportadas. Los resultados se guardan en la caché y se muestran con su fuente; si la
búsqueda falla o está limitada, la ficha sigue funcionando con los datos de la plataforma.

Si la modelo está en tu lista en otra plataforma con el mismo nombre y esta no tiene foto, se
aprovecha la de la otra (se indica de dónde viene).

Todo se pide solo al abrir la ficha (y al pulsar actualizar) y se guarda en caché unos días
(carpeta «profiles» de los datos), para no añadir carga: Chaturbate limita las peticiones (429) y
va por el mismo freno que el resto.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import re
import shutil
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote_plus, urlparse

CACHE_DIR = Path("profiles")  # relativa a la carpeta de datos (el motor trabaja allí)
MEDIA_DIR = CACHE_DIR / "media"
TTL_SECONDS = 3 * 86400
PROFILE_SCHEMA = 2  # 2: incluye nombre real, fecha de nacimiento y búsqueda online
VALID_USER = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
VALID_MEDIA_ID = re.compile(r"^[a-f0-9]{8,40}$")
_locks: dict[str, asyncio.Lock] = {}

PLATFORM_LABELS = {"chaturbate": "Chaturbate", "stripchat": "Stripchat", "amateurtv": "AmateurTV"}
PLATFORM_ALIASES = {"amateur": "amateurtv", "es.amateur": "amateurtv"}
OTHER_PLATFORMS = {
    "chaturbate": ("stripchat", "amateurtv"),
    "stripchat": ("chaturbate", "amateurtv"),
    "amateurtv": ("chaturbate", "stripchat"),
}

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
BING_IMAGES_ASYNC = "https://www.bing.com/images/async?q={query}&first=0&count=35&adlt=off&mmasync=1"
BING_IMAGES_SEARCH = "https://www.bing.com/images/search?q={query}&first=1&count=35&adlt=off&form=HDRSC2"
BING_VIDEOS_SEARCH = "https://www.bing.com/videos/search?q={query}&format=rss"
_search_lock: asyncio.Lock | None = None
_search_last = 0.0

_BLOCKED_WORDS = (
    "underage", "minor", "child", "preteen", "loli", "shota", "jailbait", "incest", "bestiality",
    "rape", "leak", "onlyfans", "fansly", "patreon", "manyvids", "private show", "show privado",
    "privados", "private video", "private recording", "clips4sale", "iwantclips", "extralunchmoney",
    "camwhores", "reallifecam", "thothub", "fapello",
)
_BLOCKED_DOMAINS = (
    "onlyfans.com", "fansly.com", "patreon.com", "manyvids.com", "mym.fans", "fanvue.com",
    "clips4sale.com", "iwantclips.com", "extralunchmoney.com", "camwhores.tv", "camwhoresbay.com",
    "reallifecam.com", "thothub.tv", "fapello.com",
)
_ADULT_TOKENS = (
    "chaturbate", "stripchat", "amateur.tv", "amateurtv", "camsoda", "webcam", "camwh", "hotrecs",
    "modelsonlive", "camsweb", "webcam-record", "porn", "sex", "xxx", "nude", "naked", "erotic",
    "adult", "milf", "fetish",
)
_ADULT_HOST_WORDS = ("porn", "cam", "sex", "adult", "xxx", "tube")
_VIDEO_HOSTS = (
    "youtube.com", "youtu.be", "xvideos.com", "pornhub.com", "xhamster.com", "redtube.com",
    "youporn.com", "spankbang.com", "eporner.com", "tnaflix.com", "dailymotion.com", "vimeo.com",
    "redgifs.com", "vk.com", "ok.ru",
)
_VIDEO_PATH_RE = re.compile(r"(?:^|/)(?:videos?|watch|video)(?:/|$)|[?&]v=|youtu\.be/", re.I)

_IMAGE_MAGIC = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}


def _key(platform: str, user: str) -> str:
    return f"{platform.lower()}__{user.lower()}"


def _paths(platform: str, user: str) -> tuple[Path, Path]:
    k = _key(platform, user)
    return CACHE_DIR / f"{k}.json", CACHE_DIR / f"{k}.img"


def _media_dir(platform: str, user: str) -> Path:
    return MEDIA_DIR / _key(platform, user)


def media_file(platform: str, user: str, mid: str) -> Path | None:
    plat = PLATFORM_ALIASES.get(str(platform or "").lower(), str(platform or "").lower())
    if (plat not in PLATFORM_LABELS or not VALID_USER.match(user or "")
            or not VALID_MEDIA_ID.match(mid or "")):
        return None
    p = _media_dir(plat, user) / f"{mid}.img"
    return p if p.exists() and p.stat().st_size > 0 else None


def cached(platform: str, user: str) -> dict | None:
    jp, _ = _paths(platform, user)
    try:
        return json.loads(jp.read_text(encoding="utf-8"))
    except Exception:
        return None


def avatar_file(platform: str, user: str) -> Path | None:
    _, ip = _paths(platform, user)
    return ip if ip.exists() and ip.stat().st_size > 0 else None


# Imágenes genéricas que el CDN de Chaturbate sirve cuando la modelo no tiene foto propia.
# Se comparan por contenido: el nombre del archivo es válido, pero no es una foto real.
_GENERIC_AVATAR_SHA256 = {
    "bd1e7963d2d705590db5bb5a1b5842cc6d2154508229a70b8bcbb62daa0f17bf",
    "3f3140a6f9a28b03915d7d3d161c0c1103eba71a102ec443a2e09261699cc481",
}
_AVATAR_CHECK: dict[str, tuple[int, int, bool]] = {}


def avatar_is_generic(platform: str, user: str) -> bool:
    """True si la foto guardada es una de las imágenes genéricas de la plataforma."""
    f = avatar_file(platform, user)
    if f is None:
        return False
    try:
        st = f.stat()
        key = str(f.resolve())
        hit = _AVATAR_CHECK.get(key)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
        result = hashlib.sha256(f.read_bytes()).hexdigest() in _GENERIC_AVATAR_SHA256
        _AVATAR_CHECK[key] = (st.st_mtime_ns, st.st_size, result)
        return result
    except OSError:
        return False


def avatar_keys() -> list[str]:
    """Modelos con foto guardada, como 'plataforma::usuario'."""
    if not CACHE_DIR.exists():
        return []
    out = []
    for p in CACHE_DIR.glob("*.img"):
        if p.stat().st_size > 0 and "__" in p.stem:
            plat, user = p.stem.split("__", 1)
            out.append(f"{plat}::{user}")
    return out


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
            async with conn.session.get(page_url, headers=headers, timeout=20) as resp:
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
    room_url = f"https://stripchat.com/{mo.get('username') or user}"
    media_sources = []
    for key in ("previewUrl", "previewUrlThumbBig"):
        preview = _http_url(mo.get(key))
        if preview:
            media_sources.append({"kind": "photo", "title": "Vista previa pública", "url": preview, "source": room_url})
            break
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
    async with conn.session.get(f"https://es.stripchat.com/{user}", headers=headers, timeout=20) as resp:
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
        async with conn.session.get(page_url, headers=page_headers, timeout=20) as resp:
            text = await resp.text(errors="ignore") if resp.status == 200 else ""
            return resp.status, text

    async def fetch_json(url: str):
        async with conn.session.get(url, headers=api_headers, timeout=20) as resp:
            if resp.status != 200:
                return resp.status, {}
            try:
                d = await resp.json(content_type=None)
            except Exception:
                d = {}
            return 200, d if isinstance(d, dict) else {}

    page_res, api_res, cache_res = await asyncio.gather(
        fetch_page(), fetch_json(api_url), fetch_json(cache_url), return_exceptions=True)
    page_status, page_html = page_res if isinstance(page_res, tuple) else (None, "")
    api_status, api_data = api_res if isinstance(api_res, tuple) else (None, {})
    cache_status, cache_data = cache_res if isinstance(cache_res, tuple) else (None, {})
    statuses = [s for s in (page_status, api_status, cache_status) if s is not None]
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


def image_mime(path: Path) -> str:
    """Tipo real de la foto guardada (la plataforma puede devolver JPEG o WebP)."""
    try:
        with path.open("rb") as fh:
            return _image_mime_bytes(fh.read(16)) or "image/jpeg"
    except Exception:
        return "image/jpeg"


async def _download_avatar(conn, url: str, dest: Path) -> None:
    try:
        async with conn.session.get(url, headers={"User-Agent": conn.headers.get("User-Agent", "Mozilla/5.0")}, timeout=20) as resp:
            if resp.status != 200:
                return
            data = await resp.read()
        # Algunos CDN sirven la imagen como application/octet-stream: manda la firma del archivo.
        if 0 < len(data) < 3 * 1024 * 1024 and _image_mime_bytes(data):
            tmp = dest.with_suffix(".imgpart")
            tmp.write_bytes(data)
            tmp.replace(dest)
    except Exception:
        pass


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
        async with conn.session.get(url, headers=headers, timeout=10) as resp:
            if resp.status != 200:
                return False
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and not ctype.startswith("image/") and "octet-stream" not in ctype:
                return False
            data = await resp.content.read(5 * 1024 * 1024 + 1)
        if not data or len(data) > 5 * 1024 * 1024 or not _image_mime_bytes(data):
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(dest)
        return True
    except Exception:
        return False


async def _store_media(conn, platform: str, user: str, raw_items: list[dict], *,
                       origin: str, limit_per_kind: tuple[int, int]) -> list[dict]:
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
        mid = hashlib.sha1(f"{origin}:{url}:{title}".encode("utf-8")).hexdigest()[:16]
        if mid in seen:
            continue
        seen.add(mid)
        counts[kind] += 1
        selected.append({
            "id": mid, "kind": kind, "title": title, "source": source,
            "origin": origin, "host": urlparse(source).netloc.lower() if source else "",
            "url": url, "fallback": fallback,
            "referer": item.get("referer") or ("https://www.bing.com/" if origin == "online" else source),
        })
    if not selected:
        return []
    media_dir = _media_dir(platform, user)
    media_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(4)

    async def one(item: dict):
        dest = media_dir / f"{item['id']}.img"
        async with sem:
            ok = await _download_media(conn, item["url"], dest, item.get("referer", ""))
            if not ok and item.get("fallback"):
                ok = await _download_media(conn, item["fallback"], dest, "https://www.bing.com/")
            if not ok:
                return None
        return {
            "id": item["id"], "kind": item["kind"], "title": item["title"],
            "source": item["source"], "origin": item["origin"], "host": item["host"],
        }

    results = await asyncio.gather(*(one(item) for item in selected))
    return [r for r in results if r]


def _cleanup_media(platform: str, user: str, keep_ids: set[str]) -> None:
    d = _media_dir(platform, user)
    if not d.exists():
        return
    for p in d.glob("*.img"):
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


# --------------------------------------------------------------------------- búsqueda online
def _parse_bing_images(text: str) -> list[dict]:
    """Extrae los resultados de imagen incrustados por Bing en su HTML/async."""
    if not text:
        return []
    patterns = (
        re.compile(r'<a[^>]+class="iusc"[^>]+m="([^"]+)"', re.S),
        re.compile(r'<a[^>]+m="([^"]+)"[^>]+class="iusc"', re.S),
    )
    out: list[dict] = []
    for rx in patterns:
        for raw in rx.findall(text):
            try:
                d = json.loads(html.unescape(raw))
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            item = {k: _clean_text(d.get(k), 300) for k in ("t", "desc", "murl", "turl", "purl")}
            if item["purl"] or item["murl"]:
                out.append(item)
        if out:
            break
    return out


def _parse_bing_videos(text: str) -> list[dict]:
    """Resultados de vídeo que Bing incrusta en la página cuando se pide en formato RSS."""
    if not text:
        return []
    metas = list(re.finditer(r'\bmmeta="([^"]+)"', text))
    out: list[dict] = []
    seen: set[str] = set()
    for i, m in enumerate(metas):
        try:
            d = json.loads(html.unescape(m.group(1)))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        purl = _clean_text(d.get("murl") or d.get("pgurl"), 300)
        turl = _clean_text(d.get("turl"), 300)
        if not purl or not turl or purl in seen:
            continue
        end = metas[i + 1].start() if i + 1 < len(metas) else min(len(text), m.end() + 6000)
        chunk = text[m.end():min(end, m.end() + 6000)]
        title = ""
        tm = (re.search(r'class="[^"]*mc_vtvc_title[^"]*"[^>]*title="([^"]*)"', chunk)
              or re.search(r'<div[^>]+class="[^"]*mc_vtvc_title[^"]*"[^>]*>(.*?)</div>', chunk, re.S))
        if tm:
            title = _clean_text(re.sub(r"<[^>]+>", " ", tm.group(1)), 140)
        seen.add(purl)
        out.append({"t": title, "purl": purl, "turl": turl, "murl": "", "desc": ""})
    return out


def _norm_handle(text: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def _looks_like_video(source: str, title: str, thumb: str) -> bool:
    host = (urlparse(source).hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in _VIDEO_HOSTS):
        return True
    if _VIDEO_PATH_RE.search(urlparse(source).path or ""):
        return True
    thumb_host = (urlparse(thumb).hostname or "").lower()
    if "ytimg.com" in thumb_host or "yt3.ggpht.com" in thumb_host:
        return True
    low = (title or "").lower()
    return " video" in f" {low}" or "vídeo" in low


def _has_adult_context(text: str, host: str) -> bool:
    if any(tok in text for tok in _ADULT_TOKENS):
        return True
    if any(word in host for word in _ADULT_HOST_WORDS):
        return True
    hostname = host.lower()
    return hostname.endswith((".xxx", ".porn", ".sex", ".adult"))


def _clean_online_results(items: list[dict], user: str, display_name: str | None, platform: str) -> dict:
    handle_norm = _norm_handle(user)
    name_norm = _norm_handle(display_name)
    if len(handle_norm) < 3 and len(name_norm) < 3:
        return {"photos": [], "videos": [], "sources": []}
    seen: set[str] = set()
    photos: list[dict] = []
    videos: list[dict] = []
    sources: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("t") or item.get("title") or "", 120)
        desc = _clean_text(item.get("desc") or item.get("description") or "", 240)
        purl = _http_url(item.get("purl") or item.get("source"))
        murl = _http_url(item.get("murl"))
        turl = _http_url(item.get("turl") or item.get("thumb")) or murl
        if not (purl or murl) or not turl:
            continue
        source = purl or murl
        host = (urlparse(source).hostname or "").lower()
        text = " ".join((title, desc, purl, murl)).lower()
        handle_norm_text = _norm_handle(text)
        relevant = (len(handle_norm) >= 3 and handle_norm in handle_norm_text) or (
            len(name_norm) >= 3 and name_norm in handle_norm_text
        )
        if not relevant:
            continue
        if any(word in text for word in _BLOCKED_WORDS):
            continue
        thumb_host = (urlparse(murl).hostname or "").lower()
        if any(dom in host or dom in thumb_host for dom in _BLOCKED_DOMAINS):
            continue
        if not _has_adult_context(text, host):
            continue
        dedupe_key = source.rstrip("/").lower()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        kind = "video" if _looks_like_video(source, title, turl) else "photo"
        entry = {
            "kind": kind, "title": title or host, "source": source,
            "thumb": turl, "image": murl, "host": host,
        }
        if kind == "video":
            if len(videos) < 5:
                videos.append(entry)
        else:
            if len(photos) < 9:
                photos.append(entry)
        if len(sources) < 8:
            sources.append({"title": title or host, "url": source, "host": host})
    return {"photos": photos, "videos": videos, "sources": sources}


async def _search_get(conn, url: str, referer: str) -> str:
    global _search_lock, _search_last
    if _search_lock is None:
        _search_lock = asyncio.Lock()
    async with _search_lock:
        now = time.monotonic()
        wait = _search_last + 1.2 - now
        if wait > 0:
            await asyncio.sleep(wait)
        _search_last = time.monotonic()
    headers = {
        "User-Agent": SEARCH_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer,
    }
    async with conn.session.get(url, headers=headers, timeout=15) as resp:
        if resp.status == 429:
            raise RuntimeError("HTTP 429")
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status}")
        return await resp.text(errors="ignore")


async def _search_online(conn, platform: str, user: str, display_name: str | None) -> dict:
    label = PLATFORM_LABELS.get(platform, platform)
    queries = [f'"{user}" {label}']
    dn = (display_name or "").strip()
    if dn and dn.lower() != user.lower() and 2 < len(dn) <= 60:
        queries.append(f'"{dn}" {label}')
    queries.append(f'"{user}" {label} video')
    raw: list[dict] = []
    errors: list[Exception] = []
    ok_queries = 0
    for q in queries[:3]:
        qe = quote_plus(q)
        referer = "https://www.bing.com/images/search?q=" + qe
        items: list[dict] = []
        try:
            text = await _search_get(conn, BING_IMAGES_ASYNC.format(query=qe), referer)
            items = _parse_bing_images(text)
            if not items:
                text = await _search_get(conn, BING_IMAGES_SEARCH.format(query=qe), referer)
                items = _parse_bing_images(text)
            ok_queries += 1
        except Exception as exc:
            errors.append(exc)
        raw.extend(items)
    video_q = quote_plus(f'"{user}" {label}')
    try:
        text = await _search_get(conn, BING_VIDEOS_SEARCH.format(query=video_q),
                                 "https://www.bing.com/videos/search?q=" + video_q)
        raw.extend(_parse_bing_videos(text))
        ok_queries += 1
    except Exception as exc:
        errors.append(exc)
    if ok_queries == 0 and errors:
        raise errors[-1]
    return _clean_online_results(raw, user, display_name, platform)


async def _safe_other_fetch(fetcher, conn, user: str) -> dict | None:
    try:
        res = await asyncio.wait_for(fetcher(conn, user), timeout=15)
    except Exception:
        return None
    return res if isinstance(res, dict) and res.get("ok") else None


async def _other_profiles(connectors: dict, platform: str, user: str) -> list[dict]:
    tasks = []
    for plat in OTHER_PLATFORMS.get(platform, ()):
        conn = connectors.get(plat)
        fetcher = FETCHERS.get(plat)
        if conn is None or fetcher is None:
            continue
        tasks.append((plat, asyncio.create_task(_safe_other_fetch(fetcher, conn, user))))
    out = []
    for plat, task in tasks:
        try:
            res = await task
        except Exception:
            res = None
        if not res:
            continue
        out.append({
            "platform": plat,
            "label": PLATFORM_LABELS.get(plat, plat),
            "url": res.get("room_url") or "",
            "display_name": res.get("display_name"),
            "followers": res.get("followers"),
            "age": res.get("age"),
            "location": res.get("location"),
            "languages": res.get("languages") or [],
            "about": (res.get("about") or "")[:280],
            "extra": (res.get("extra") or [])[:8],
            "is_live": bool(res.get("is_live")),
            "avatar_url": res.get("avatar_url"),
        })
    return out


def _online_error_msg(exc: BaseException) -> str:
    text = str(exc)
    if "429" in text:
        return "El buscador está limitando las peticiones; se reintentará al actualizar."
    if "Timeout" in type(exc).__name__ or "timed out" in text.lower():
        return "La búsqueda en internet tardó demasiado; se reintentará al actualizar."
    return f"No se pudo buscar en internet ({type(exc).__name__})."


async def _online_enrich(connectors: dict, conn, platform: str, user: str,
                         display_name: str | None) -> tuple[dict, list[dict], list[dict]]:
    search_res, other_res = await asyncio.gather(
        _search_online(conn, platform, user, display_name),
        _other_profiles(connectors, platform, user),
        return_exceptions=True,
    )
    now = int(time.time())
    online: dict = {"status": "ok", "queried_at": now, "sources": []}
    media_items: list[dict] = []
    if isinstance(search_res, Exception):
        online["status"] = "error"
        online["msg"] = _online_error_msg(search_res)
    elif isinstance(search_res, dict):
        sources = search_res.get("sources") or []
        online["sources"] = sources[:8]
        for item in (search_res.get("photos") or [])[:6]:
            media_items.append({
                "kind": "photo", "title": item.get("title", ""),
                "source": item.get("source", ""), "thumb": item.get("thumb", ""),
                "image": item.get("image", ""), "referer": item.get("source") or "https://www.bing.com/",
            })
        for item in (search_res.get("videos") or [])[:4]:
            media_items.append({
                "kind": "video", "title": item.get("title", ""),
                "source": item.get("source", ""), "thumb": item.get("thumb", ""),
                "referer": "https://www.bing.com/",
            })
        if not sources and not media_items:
            online["status"] = "empty"
        elif not search_res.get("photos") and not search_res.get("videos"):
            online["status"] = "ok"
    other_profiles = other_res if isinstance(other_res, list) else []
    return online, other_profiles, media_items


def _without_online(prof: dict, online: bool) -> dict:
    """Con la búsqueda en internet desactivada, la ficha solo muestra datos de la plataforma."""
    if online or not isinstance(prof, dict):
        return prof
    out = {k: v for k, v in prof.items() if k not in ("online", "other_profiles")}
    if isinstance(out.get("media"), list):
        out["media"] = [m for m in out["media"] if isinstance(m, dict) and m.get("origin") != "online"]
    return out


async def get_profile(connectors: dict, platform: str, user: str, refresh: bool = False,
                      online: bool = False) -> dict:
    """Perfil de la caché si es reciente; si no (o si se pide), lo descarga de la plataforma.

    Con `online=True` (lo activa la API si el ajuste `profile_online_search` está activo) también
    busca fotos/vídeos públicos en internet y perfiles públicos con el mismo nombre en las otras
    plataformas soportadas.
    """
    platform = str(platform or "").lower()
    platform = PLATFORM_ALIASES.get(platform, platform)
    if not VALID_USER.match(user or ""):
        return {"ok": False, "msg": "Nombre de usuario no válido."}
    if platform not in FETCHERS:
        return {"ok": False, "msg": "Esta plataforma no ofrece un perfil público que se pueda leer."}
    old = cached(platform, user)
    old_fresh = bool(old and old.get("schema") == PROFILE_SCHEMA
                     and time.time() - old.get("fetched_at", 0) < TTL_SECONDS)
    if old_fresh and not refresh and (not online or "online" in old):
        return {**_without_online(old, online), "cached": True}
    conn = connectors.get(platform)
    if conn is None:
        return {**_without_online(old, online), "cached": True, "stale": True} if old else {"ok": False, "msg": "El motor aún está arrancando."}
    lock = _locks.setdefault(_key(platform, user), asyncio.Lock())
    started = time.time()
    async with lock:
        again = cached(platform, user)
        # Solo se reutiliza si otra petición en paralelo acaba de escribir la caché mientras esperábamos
        # (con «Actualizar» se fuerza una descarga nueva aunque la caché tenga segundos).
        if (isinstance(again, dict) and again.get("schema") == PROFILE_SCHEMA
                and again.get("fetched_at", 0) >= started
                and (not online or "online" in again)):
            return {**_without_online(again, online), "cached": True}
        try:
            prof = await asyncio.wait_for(FETCHERS[platform](conn, user), timeout=60)
        except Exception as e:  # incluye RateLimited (429) y cortes de red
            msg = "La plataforma está limitando las peticiones; se reintentará más tarde." if "429" in str(e) else f"No se pudo descargar el perfil ({type(e).__name__})."
            prof = {"ok": False, "msg": msg}
        if not prof.get("ok"):
            return ({**_without_online(old, online), "cached": True, "stale": True, "msg": prof.get("msg")}
                    if old else prof)
        raw_platform_media = prof.pop("_media_sources", []) or []
        try:
            media = await asyncio.wait_for(
                _store_media(conn, platform, user, raw_platform_media, origin="platform", limit_per_kind=(4, 2)),
                timeout=25,
            )
        except Exception:
            media = []
        other_profiles: list[dict] = []
        stale_online_media: list[dict] = []
        if online:
            try:
                online_info, other_profiles, online_media_items = await asyncio.wait_for(
                    _online_enrich(connectors, conn, platform, user, prof.get("display_name")),
                    timeout=35,
                )
            except Exception as e:
                online_info = {"status": "error", "queried_at": int(time.time()),
                               "msg": _online_error_msg(e), "sources": []}
                other_profiles, online_media_items = [], []
            if online_info.get("status") == "error" and isinstance(old, dict):
                # Si el buscador falla (429, corte...), se conserva lo último que sí se encontró.
                prev = old.get("online")
                if isinstance(prev, dict) and prev.get("status") in ("ok", "empty"):
                    online_info = {**prev, "stale": True, "msg": online_info.get("msg")}
                    if isinstance(old.get("other_profiles"), list):
                        other_profiles = old["other_profiles"]
                    for m in old.get("media") or []:
                        if (isinstance(m, dict) and m.get("origin") == "online" and m.get("id")
                                and media_file(platform, user, str(m["id"]))):
                            stale_online_media.append(m)
            if online_media_items:
                try:
                    online_media = await asyncio.wait_for(
                        _store_media(conn, platform, user, online_media_items, origin="online", limit_per_kind=(6, 4)),
                        timeout=25,
                    )
                except Exception:
                    online_media = []
                media.extend(online_media)
            media.extend(stale_online_media)
            prof["online"] = online_info
            prof["other_profiles"] = other_profiles
        prof["media"] = media
        prof["schema"] = PROFILE_SCHEMA
        prof["fetched_at"] = time.time()
        CACHE_DIR.mkdir(exist_ok=True)
        jp, ip = _paths(platform, user)
        if prof.get("avatar_url"):
            await _download_avatar(conn, prof["avatar_url"], ip)
        if not avatar_file(platform, user):
            for op in other_profiles:
                au = op.get("avatar_url")
                conn2 = connectors.get(op.get("platform", ""))
                if au and conn2:
                    await _download_avatar(conn2, au, ip)
                    if avatar_file(platform, user):
                        prof["avatar_from"] = op.get("platform")
                        break
            if not avatar_file(platform, user):
                # Sin foto en esta plataforma: se usa la de otra donde la sigas con el mismo nombre
                other = _other_avatar(platform, user)
                if other:
                    other_platform, other_file = other
                    try:
                        shutil.copyfile(other_file, ip)
                        prof["avatar_from"] = other_platform
                    except OSError:
                        pass
        for op in other_profiles:
            op.pop("avatar_url", None)
        _cleanup_media(platform, user, {m["id"] for m in media if isinstance(m, dict) and m.get("id")})
        tmp = jp.with_suffix(".jsonpart")
        tmp.write_text(json.dumps(prof, ensure_ascii=False), encoding="utf-8")
        tmp.replace(jp)
        return {**prof, "cached": False}


async def ensure_avatar(connectors: dict, platform: str, user: str) -> bool:
    """Descarga la foto de perfil si falta (o es una imagen genérica). True si hay foto real."""
    platform = PLATFORM_ALIASES.get(str(platform or "").lower(), str(platform or "").lower())
    if not VALID_USER.match(user or ""):
        return False
    if avatar_file(platform, user) and not avatar_is_generic(platform, user):
        return True
    # Se fuerza la descarga: si no, una ficha guardada hace días (sin foto) no se reintenta
    # hasta que caduque la caché, aunque la modelo ya esté en directo.
    prof = await get_profile(connectors, platform, user, online=False, refresh=True)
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
