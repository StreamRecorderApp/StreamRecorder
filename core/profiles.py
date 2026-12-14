"""Perfil público de cada modelo (para su ficha en la app).

Solo se usa lo que la propia plataforma publica en el perfil de la modelo: nombre que muestra,
foto, descripción, idiomas, intereses, seguidores, edad (si no la oculta), la zona que ella
indica, los enlaces que ella misma escribe en su descripción o lista de deseos y algunos datos
que publica (género, pelo, ojos...). No se guarda el «nombre real» aunque la plataforma lo
devuelva, ni se busca nada fuera de la plataforma.

Si la modelo está en tu lista en otra plataforma con el mismo nombre y esta no tiene foto, se
aprovecha la de la otra (se indica de dónde viene).

Se pide solo al abrir la ficha y se guarda en caché unos días (carpeta «profiles» de los datos),
para no añadir carga: Chaturbate limita las peticiones (429) y va por el mismo freno que el resto.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
import shutil

CACHE_DIR = Path("profiles")  # relativa a la carpeta de datos (el motor trabaja allí)
TTL_SECONDS = 3 * 86400
VALID_USER = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
_locks: dict[str, asyncio.Lock] = {}

LANG_NAMES = {
    "en": "inglés", "es": "español", "it": "italiano", "fr": "francés", "de": "alemán", "pt": "portugués",
    "ru": "ruso", "uk": "ucraniano", "pl": "polaco", "ro": "rumano", "nl": "neerlandés", "cs": "checo",
    "hu": "húngaro", "tr": "turco", "ja": "japonés", "ko": "coreano", "zh": "chino", "ar": "árabe",
    "he": "hebreo", "sv": "sueco", "no": "noruego", "da": "danés", "fi": "finés", "el": "griego",
    "bg": "búlgaro", "sr": "serbio", "hr": "croata", "sk": "eslovaco", "lt": "lituano", "lv": "letón",
    "et": "estonio", "th": "tailandés", "vi": "vietnamita", "id": "indonesio", "tl": "tagalo", "hi": "hindi",
}


def _key(platform: str, user: str) -> str:
    return f"{platform.lower()}__{user.lower()}"


def _paths(platform: str, user: str) -> tuple[Path, Path]:
    k = _key(platform, user)
    return CACHE_DIR / f"{k}.json", CACHE_DIR / f"{k}.img"


def cached(platform: str, user: str) -> dict | None:
    jp, _ = _paths(platform, user)
    try:
        return json.loads(jp.read_text(encoding="utf-8"))
    except Exception:
        return None


def avatar_file(platform: str, user: str) -> Path | None:
    _, ip = _paths(platform, user)
    return ip if ip.exists() and ip.stat().st_size > 0 else None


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


def _extras(*items: tuple[str, object]) -> list[dict]:
    """Datos públicos de la ficha como [{key, value}], sin los vacíos."""
    out = []
    for key, value in items:
        text = str(value or "").strip()
        if text:
            out.append({"key": key, "value": text[:120]})
    return out


async def _chaturbate(conn, user: str) -> dict:
    status, d = await conn._api_get_json(f"https://chaturbate.com/api/biocontext/{user}/")
    if status == 404:
        return {"ok": False, "msg": "Chaturbate no encuentra esa sala."}
    if status != 200 or not isinstance(d, dict):
        return {"ok": False, "msg": f"Chaturbate no devolvió el perfil (HTTP {status})."}
    langs = [x.strip() for x in str(d.get("languages") or "").split(",") if x.strip()]
    age = d.get("display_age")
    return {
        "ok": True,
        "display_name": None,
        "about": _plain(d.get("about_me")),
        "languages": langs,
        "interests": [str(x) for x in (d.get("interested_in") or [])][:12],
        "interests_label": "Le interesan",
        "followers": d.get("follower_count"),
        "age": age if isinstance(age, int) and age > 0 else None,
        "location": (d.get("location") or "").strip() or None,
        "status_text": None,
        "last_broadcast": d.get("last_broadcast"),
        "room_url": f"https://chaturbate.com/{user}/",
        "avatar_url": f"https://thumb.live.mmcdn.com/ri/{user}.jpg",
        "links": _links(d.get("about_me"), d.get("wish_list")),
        "extra": _extras(
            ("gender", d.get("sex")),
            ("body", d.get("body_decorations")),
            ("fanclub", f"{d.get('fan_club_cost')} tokens" if d.get("performer_has_fanclub") and d.get("fan_club_cost") else ""),
        ),
    }


async def _stripchat(conn, user: str) -> dict:
    headers = {
        "User-Agent": conn.headers.get("User-Agent", "Mozilla/5.0"),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        "Referer": "https://es.stripchat.com/",
    }
    async with conn.session.get(f"https://es.stripchat.com/{user}", headers=headers, timeout=20) as resp:
        if resp.status != 200:
            return {"ok": False, "msg": f"Stripchat no devolvió el perfil (HTTP {resp.status})."}
        text = await resp.text(errors="ignore")
    m = re.search(r"window\.__PRELOADED_STATE__\s*=\s*", text)
    if not m:
        return {"ok": False, "msg": "No se encontró el perfil en la página de Stripchat."}
    try:
        state, _ = json.JSONDecoder().raw_decode(text[m.end():])
        mo = state["viewCam"]["model"]
    except Exception:
        return {"ok": False, "msg": "No se pudo leer el perfil de Stripchat."}
    if not isinstance(mo, dict) or not mo:
        return {"ok": False, "msg": "Stripchat no encuentra a esa modelo."}
    country = (mo.get("country") or "").strip()
    city = (mo.get("city") or "").strip()
    location = ", ".join(x for x in (city, country.upper() if len(country) == 2 else country) if x) or None
    age = mo.get("age")
    langs = [LANG_NAMES.get(str(c).lower(), str(c).upper()) for c in (mo.get("languages") or [])]
    interests = [str(x).replace("-", " ") for x in (mo.get("interests") or [])][:12]
    return {
        "ok": True,
        "display_name": (mo.get("name") or "").strip() or None,
        "about": _plain(mo.get("description")),
        "languages": langs,
        "interests": interests,
        "interests_label": "Intereses",
        "followers": mo.get("favoritedCount"),
        "age": age if isinstance(age, int) and age > 0 and not mo.get("isAgeHidden") else None,
        "location": location,
        "status_text": _plain(mo.get("offlineStatus"), 300) or None,
        "last_broadcast": None,
        "room_url": f"https://stripchat.com/{mo.get('username') or user}",
        "avatar_url": mo.get("avatarUrlThumb") or mo.get("avatarUrl"),
        "links": _links(mo.get("description"), mo.get("amazonWishlist")),
        "extra": _extras(
            ("gender", mo.get("gender")),
            ("interested", ", ".join(str(x) for x in (mo.get("interestedIn") or []))),
            ("hair", mo.get("hairColor")),
            ("eyes", mo.get("eyeColor")),
            ("ethnicity", mo.get("ethnicity")),
            ("body", mo.get("bodyType")),
            ("pornstar", "Sí" if mo.get("isPornStar") else ""),
        ),
    }


async def _amateur(conn, user: str) -> dict:
    """Perfil público de AmateurTV: la API del directo ya trae la foto y el tema del show."""
    headers = {
        "User-Agent": conn.headers.get("User-Agent", "Mozilla/5.0"),
        "Accept": "application/json, */*",
        "Referer": f"https://www.amateur.tv/{user}",
    }
    url = f"https://www.amateur.tv/v3/readmodel/show/{user}/es"
    try:
        async with conn.session.get(url, headers=headers, timeout=20) as resp:
            if resp.status == 404:
                return {"ok": False, "msg": "AmateurTV no encuentra esa sala."}
            if resp.status != 200:
                return {"ok": False, "msg": f"AmateurTV no devolvió el perfil (HTTP {resp.status})."}
            d = await resp.json(content_type=None)
    except Exception:
        return {"ok": False, "msg": "No se pudo leer el perfil de AmateurTV."}
    if not isinstance(d, dict) or not d:
        return {"ok": False, "msg": "AmateurTV no encuentra esa sala."}
    img = d.get("img") or {}
    optimized = img.get("optimized") or {}
    avatar = img.get("thumb") or optimized.get("thumb") or img.get("full") or optimized.get("full")
    skills = [str(x) for x in
              (list(d.get("normalPrivateSkills") or []) + list(d.get("exclusivePrivateSkills") or []))][:12]
    return {
        "ok": True,
        "display_name": None,
        "about": "",
        "languages": [],
        "interests": skills,
        "interests_label": "Lo que ofrece",
        "followers": None,
        "age": None,
        "location": None,
        "status_text": _plain(d.get("topic"), 300) or None,
        "last_broadcast": None,
        "room_url": f"https://www.amateur.tv/{user}",
        "avatar_url": avatar if isinstance(avatar, str) and avatar.startswith("http") else None,
        "links": _links(d.get("topic")),
        "extra": [],
    }


FETCHERS = {"chaturbate": _chaturbate, "stripchat": _stripchat, "amateurtv": _amateur, "amateur": _amateur}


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


async def get_profile(connectors: dict, platform: str, user: str, refresh: bool = False) -> dict:
    """Perfil de la caché si es reciente; si no (o si se pide), lo descarga de la plataforma."""
    platform = platform.lower()
    if not VALID_USER.match(user or ""):
        return {"ok": False, "msg": "Nombre de usuario no válido."}
    if platform not in FETCHERS:
        return {"ok": False, "msg": "Esta plataforma no ofrece un perfil público que se pueda leer."}
    old = cached(platform, user)
    if old and not refresh and time.time() - old.get("fetched_at", 0) < TTL_SECONDS:
        return {**old, "cached": True}
    conn = connectors.get(platform)
    if conn is None:
        return old and {**old, "cached": True, "stale": True} or {"ok": False, "msg": "El motor aún está arrancando."}
    lock = _locks.setdefault(_key(platform, user), asyncio.Lock())
    async with lock:
        again = cached(platform, user)
        if again and again is not old and time.time() - again.get("fetched_at", 0) < 30:
            return {**again, "cached": True}
        try:
            prof = await asyncio.wait_for(FETCHERS[platform](conn, user), timeout=60)
        except Exception as e:  # incluye RateLimited (429) y cortes de red
            msg = "La plataforma está limitando las peticiones; se reintentará más tarde." if "429" in str(e) else f"No se pudo descargar el perfil ({type(e).__name__})."
            prof = {"ok": False, "msg": msg}
        if not prof.get("ok"):
            return {**old, "cached": True, "stale": True, "msg": prof.get("msg")} if old else prof
        prof["fetched_at"] = time.time()
        CACHE_DIR.mkdir(exist_ok=True)
        jp, ip = _paths(platform, user)
        if prof.get("avatar_url"):
            await _download_avatar(conn, prof["avatar_url"], ip)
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
        tmp = jp.with_suffix(".jsonpart")
        tmp.write_text(json.dumps(prof, ensure_ascii=False), encoding="utf-8")
        tmp.replace(jp)
        return {**prof, "cached": False}


async def ensure_avatar(connectors: dict, platform: str, user: str) -> bool:
    """Descarga la foto de perfil si falta (aunque el perfil ya esté en caché). True si hay foto."""
    platform = platform.lower()
    if not VALID_USER.match(user or ""):
        return False
    if avatar_file(platform, user):
        return True
    prof = await get_profile(connectors, platform, user)
    if avatar_file(platform, user):
        return True
    url = prof.get("avatar_url") if isinstance(prof, dict) else None
    conn = connectors.get(platform)
    if conn is None or not url:
        return False
    CACHE_DIR.mkdir(exist_ok=True)
    _, ip = _paths(platform, user)
    await _download_avatar(conn, url, ip)
    return avatar_file(platform, user) is not None
