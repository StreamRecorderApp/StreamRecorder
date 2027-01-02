"""API JSON + eventos en directo (SSE) del motor, para la app de escritorio nueva (Tauri).

Reutiliza la lógica del panel web (web_panel.py) para no duplicarla. Solo escucha en 127.0.0.1,
exige un token de proceso (core/auth.py) en todas las rutas salvo las públicas y, además, rechaza
peticiones con Origin de otro sitio. Así ninguna web abierta en el navegador puede manejar el
programa, aunque el puerto sea local.
"""
from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import platform as _platform
import re
import secrets
import shutil
import socket
import sys
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse, urlsplit

import aiohttp
from aiohttp import web
import yaml

import web_panel as wp
from core import auth, auto_tags, encoders, hwaccel, i18n, library, log_buffer, models_store, posts, profiles, system_utils
from core.atomic_io import write_json_atomic
from core.config_manager import ConfigManager, bundled_ffmpeg, ffmpeg_proxy_args, proxy_url
from core.encoders import CODECS
from core.session_manager import SessionManager
from core.url_safety import (
    FetchedText,
    MAX_MANIFEST_BYTES,
    bounded_manifest_bytes,
    hls_playlist_urls_allowed as _hls_playlist_urls_allowed,
    ip_is_global as _ip_is_global,
    is_hls_playlist as _is_hls_playlist_shared,
    local_validated_playlist_url,
    loopback_bypass_proxy_env,
    redact_url as _redact_url,
    redact_webhook_tokens as _redact_webhook_tokens,
    resolve_validated_hls_playlist as _resolve_validated_hls_playlist,
    safe_remote_url as _safe_remote_url,
)

# Orígenes permitidos: WebView de Tauri en Windows y el servidor de desarrollo de Vite
ALLOWED_ORIGINS = {
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
}
_PROTECTED_PREFIXES = ("/api/", "/library/", "/thumb/", "/cleanup/")

# Rutas que no piden token: el panel (pone la cookie), el formulario de acceso, el latido de la
# app, el manifiesto de actualización (el plugin de Tauri lo pide sin cabeceras y solo expone
# datos públicos del release) y los proxies del visor, cuya URL ya lleva un token de capacidad
# imposible de adivinar.
_PUBLIC_PATHS = {"/", "/login", "/api/ping", "/api/updates/latest.json"}
_PUBLIC_PREFIXES = ("/api/live/hls/", "/api/live/remux/", "/api/live/seg/")

def _login_page(error: str = "") -> str:
    """Formulario de acceso, en el idioma de la petición."""
    lang = i18n.get_language()
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>StreamRecorder</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #14161a;
         color: #e7e9ee; font: 15px/1.5 system-ui, sans-serif; }}
  form {{ background: #1d2026; padding: 28px; border-radius: 14px; width: min(380px, 88vw);
         border: 1px solid #2c3038; }}
  h1 {{ font-size: 18px; margin: 0 0 4px; }}
  p {{ margin: 0 0 18px; color: #9aa1ad; font-size: 13px; }}
  code {{ color: #c9ced8; }}
  input {{ width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: 8px;
          border: 1px solid #333944; background: #14161a; color: inherit; font: inherit; }}
  button {{ margin-top: 14px; width: 100%; padding: 10px; border: 0; border-radius: 8px;
           background: #e0555a; color: white; font: inherit; font-weight: 600; cursor: pointer; }}
  .error {{ color: #ff8a8f; font-size: 13px; margin-top: 10px; }}
</style>
</head>
<body>
<form method="post" action="/login">
  <h1>StreamRecorder</h1>
  <p>{i18n.tr('Escribe el token del motor para abrir el panel. Está en <code>.engine_token</code> dentro de la carpeta de datos (o es el <code>SR_ENGINE_TOKEN</code> que hayas configurado).')}</p>
  <input type="password" name="token" autofocus autocomplete="current-password" placeholder="{i18n.tr('Token del motor')}">
  <button type="submit">{i18n.tr('Abrir')}</button>
  {error}
</form>
</body>
</html>"""


def _same_origin(request: web.Request, origin: str) -> bool:
    if not origin or not request.host:
        return False
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    return origin.rstrip("/").lower() == f"{request.scheme}://{request.host}".lower()


def _request_hostname(request: web.Request) -> str:
    host = (request.host or "").strip().lower()
    if not host:
        return ""
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if ":" in host else host


def _host_is_loopback(request: web.Request) -> bool:
    """El panel local solo se abre por un nombre de loopback, nunca por un Host arbitrario."""
    host = _request_hostname(request)
    if not host:
        return False
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _origin_of_request(request: web.Request) -> str:
    origin = (request.headers.get("Origin") or "").strip()
    if origin:
        return origin
    referer = (request.headers.get("Referer") or "").strip()
    if not referer:
        return ""
    try:
        parsed = urlsplit(referer)
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}"


_DIAG_TOKEN_RE = re.compile(r"(?i)\b(token|key|sig|signature|auth|password)=([^&\s\"']+)")
_DIAG_TG_RE = re.compile(r"(?i)(api\.telegram\.org/bot)[^/\s\"']+")


def _redact_diag_text(text: object) -> str:
    value = _redact_webhook_tokens(str(text))
    value = _DIAG_TOKEN_RE.sub(r"\1=[redacted]", value)
    value = _DIAG_TG_RE.sub(r"\1[redacted]", value)
    return value


def _redact_diag_path(value: object) -> str:
    text = str(value)
    try:
        home = str(Path.home())
    except Exception:
        home = ""
    if home and (text == home or text.startswith(home + "/") or text.startswith(home + "\\")):
        return "~" + text[len(home):]
    return text


def _redact_diag_path_value(value: object) -> object:
    """Redacta una ruta o una lista/diccionario de rutas (p. ej. previous_temp_dirs)."""
    if isinstance(value, str):
        return _redact_diag_path(value)
    if isinstance(value, list):
        return [_redact_diag_path_value(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_redact_diag_path_value(v) for v in value)
    if isinstance(value, dict):
        return {k: _redact_diag_path_value(v) for k, v in value.items()}
    return value


def _redact_diagnostics_settings(settings: dict) -> dict:
    """Copia los ajustes quitando tokens, contraseñas, chat de Telegram y webhooks."""
    out: dict = {}
    for key, value in (settings or {}).items():
        name = str(key)
        lower = name.lower()
        if any(hint in lower for hint in ("token", "password", "secret", "chat_id")):
            out[name] = "[redacted]" if value not in (None, "", False) else value
        elif lower == "webhook_url":
            out[name] = "[redacted]" if value else value
        elif lower == "proxy_url" and value:
            out[name] = _redact_url(str(value))
        else:
            out[name] = value
    return out


def _cors_headers(request: web.Request) -> dict[str, str]:
    """Cabeceras CORS para un origen permitido (vacías si el origen no lo es).

    Hay que añadirlas antes de `prepare()` en las respuestas en streaming (segmentos del visor
    y eventos SSE): una vez enviadas las cabeceras, ya no se pueden modificar desde el
    middleware y el navegador rechazaría la respuesta (XHR con estado 0).
    """
    origin = request.headers.get("Origin")
    if not origin or not (origin in ALLOWED_ORIGINS or _same_origin(request, origin)):
        return {}
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Range, X-SR-Token, X-SR-Lang",
        "Access-Control-Expose-Headers": "Content-Range, Content-Length, Accept-Ranges",
        "Vary": "Origin",
    }


@contextlib.asynccontextmanager
async def _open_remote(conn, url: str, headers: dict, timeout):
    """GET remoto validando cada salto de una redirección.

    aiohttp seguiría una redirección a `http://127.0.0.1` aunque la URL original fuera pública.
    Aquí se comprueba el destino de cada salto y se corta a los seis.
    """
    for _ in range(6):
        if not await _safe_remote_url(url):
            raise web.HTTPForbidden(text=i18n.tr("Destino no permitido"))
        async with conn.session.get(
            url, headers=headers, timeout=timeout, allow_redirects=False
        ) as resp:
            if resp.status not in (301, 302, 303, 307, 308):
                yield resp
                return
            loc = resp.headers.get("Location")
            if not loc:
                raise web.HTTPBadGateway()
            url = urljoin(url, loc)
            pu = urlparse(url)
            headers = {**conn.headers,
                       "Referer": f"{pu.scheme}://{pu.netloc}/",
                       "Origin": f"{pu.scheme}://{pu.netloc}"}
    raise web.HTTPBadGateway()


def _client_is_local(request: web.Request) -> bool:
    try:
        return ipaddress.ip_address(request.remote or "").is_loopback
    except ValueError:
        return False


async def _live_playlists_usable(fetch, video_url: str, audio_url: str | None) -> bool:
    """Comprueba que las listas cacheadas por el grabador siguen sirviendo.

    Hay que validar también la de audio: puede caducar aunque la de vídeo responda y
    entonces el visor se queda pidiendo una URL muerta (HTTP 404/424).
    """
    if not video_url or not video_url.startswith(("http://", "https://")):
        return False
    if not _is_hls_playlist(await fetch(video_url)):
        return False
    if audio_url:
        if not audio_url.startswith(("http://", "https://")):
            return False
        if not _is_hls_playlist(await fetch(audio_url)):
            return False
    return True


def _live_playlist_should_abort(why: str, failures: int) -> bool:
    """Un fallo HTTP de la lista (token caducado, 404/424...) no se arregla reintentando
    la misma URL: se corta pronto para que el reproductor pida un enlace nuevo."""
    if why.startswith("HTTP 4"):
        return True
    return failures >= 3


def _live_playlist_expired(why: str) -> bool:
    """True si el fallo es de un enlace caducado/agotado y conviene pedir uno nuevo."""
    from platforms.base import EXPIRED_PLAYLIST_STATUSES
    return any(why.startswith(f"HTTP {code}") for code in EXPIRED_PLAYLIST_STATUSES)


def _is_hls_playlist(text: object) -> bool:
    """True solo si el texto es una lista HLS de verdad (helper compartido)."""
    return _is_hls_playlist_shared(text)


def _is_client_disconnect(exc: BaseException) -> bool:
    """Errores de escritura al reproductor cuando cierra o cambia de canal."""
    return (isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError))
            or type(exc).__name__ in ("ClientConnectionResetError", "ConnectionResetError"))


def _upstream_status_reason(status: int) -> str:
    return f"HTTP {status}" if status else i18n.tr("sin respuesta (red o tiempo de espera)")


def _live_headers(conn, url: str) -> dict:
    pu = urlparse(url)
    return {**conn.headers,
            "Referer": f"{pu.scheme}://{pu.netloc}/",
            "Origin": f"{pu.scheme}://{pu.netloc}"}


async def _fetch_playlist_result(conn, url: str) -> tuple[str, str]:
    """(texto, motivo) de una lista del visor; el texto queda vacío si falló."""
    if not await _safe_remote_url(url):
        return "", i18n.tr("destino no permitido")
    try:
        status, _, body = await conn._media_fetch(url, _live_headers(conn, url), timeout=10)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        text = str(exc).strip()
        return "", (f"{type(exc).__name__}: {text[:120]}" if text else type(exc).__name__)
    if status != 200:
        return "", _upstream_status_reason(status)
    if not body:
        return "", i18n.tr("respuesta vacía")
    # Una lista de reproducción nunca es grande: se corta para que una respuesta
    # manipulada no llene la memoria.
    return body[: 1 << 20].decode("utf-8", errors="replace"), ""


async def _fetch_playlist(conn, url: str) -> str:
    text, _ = await _fetch_playlist_result(conn, url)
    return text


async def _fetch_validated_remux_playlist(conn, url: str) -> dict[str, str] | None:
    """Descarga y valida una sola vez la lista HLS que leerá ffmpeg en el remux del visor.

    Falla cerrado ante MPD/XML, respuestas que no son HLS o URLs embebidas no públicas;
    si la lista es maestra, resuelve y valida también sus variantes y audios EXT-X-MEDIA
    en Python (W-01). Las playlists validadas se sirven a ffmpeg desde loopback, nunca la
    maestra remota; sus segmentos/claves/mapas también pasan por el proxy local, que
    descarga en Python validando cada salto de redirección (W-02).
    """
    if not await _safe_remote_url(url):
        return None
    try:
        fetch_result = await conn._media_fetch(
            url, _live_headers(conn, url), timeout=15,
        )
    except asyncio.CancelledError:
        raise
    except Exception:
        return None
    status, ctype, body = fetch_result
    if status != 200 or not body:
        return None
    low = str(ctype or "").lower()
    if "dash+xml" in low or "xml" in low:
        return None
    path_only = url.split("?", 1)[0].split("#", 1)[0].lower()
    if not path_only.endswith(".m3u8") and ("mpegurl" in low or "m3u8" in low):
        return None
    raw = bounded_manifest_bytes(body, MAX_MANIFEST_BYTES)
    if raw is None:
        return None
    text = raw.decode("utf-8", "replace")
    if not _is_hls_playlist(text):
        return None
    final_url = getattr(fetch_result, "final_url", None) or url

    async def _fetch_child(child_url: str) -> str | None:
        if not await _safe_remote_url(child_url):
            return None
        try:
            child_result = await conn._media_fetch(
                child_url, _live_headers(conn, child_url), timeout=15,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            return None
        c_status, c_ctype, c_body = child_result
        if c_status != 200 or not c_body:
            return None
        c_low = str(c_ctype or "").lower()
        if "dash+xml" in c_low or "xml" in c_low:
            return None
        raw_child = bounded_manifest_bytes(c_body, MAX_MANIFEST_BYTES)
        if raw_child is None:
            return None
        child_final_url = getattr(child_result, "final_url", None) or child_url
        return FetchedText(
            raw_child.decode("utf-8", "replace"), child_final_url,
        )

    return await _resolve_validated_hls_playlist(
        text, final_url, fetch_text=_fetch_child, validate=_safe_remote_url,
    )


async def _resolve_live_playlist(e: dict) -> tuple[str, str, str] | None:
    """Resuelve una sola vez la lista maestra del proxy y reutiliza el texto si es media.

    Devuelve (url, texto, motivo) de la primera petición para que quien la pida no
    tenga que volver a descargarla; None si ya estaba resuelta o cambió de variante.
    """
    if e.get("resolved"):
        return None
    url = e["url"]
    text, why = await _fetch_playlist_result(e["connector"], url)
    if not _is_hls_playlist(text):
        return url, "", why or i18n.tr("la respuesta no es una lista HLS (#EXTM3U ausente)")
    if "#EXT-X-STREAM-INF" in text:
        resolution = await e["connector"]._resolve_playlists(url, text)
        if resolution.mouflon_secret:
            e["mouflon_secret"] = resolution.mouflon_secret
        if resolution.video_url:
            e["url"] = resolution.video_url
        if resolution.audio_url:
            e["audio"] = resolution.audio_url
        if resolution.ok or resolution.video_url:
            e["resolved"] = True
        if e.get("url") != url:
            return None  # hay que pedir la variante concreta (una sola vez)
        if not e["resolved"]:
            return url, "", i18n.tr("no se pudo resolver la lista maestra")
        if not e.get("audio"):
            return url, text, ""
        return None
    e["resolved"] = True
    return url, text, ""


def _live_label(e: dict) -> str:
    """Modelo y sesión a los que pertenece un proxy del visor, para los avisos."""
    key = str(e.get("key") or "?")
    session = str(e.get("session") or "")
    return f"{key} [{session}]" if session and session != key else key


def _live_diag(e: dict, slot: str, ok: bool, detail: str = "", now: float | None = None) -> None:
    """Registra fallos del proxy del visor con modelo/sesión, sin repetirlos cada petición.

    Un CDN caído hace que el reproductor pida listas y segmentos cada pocos segundos: se
    avisa del primer fallo y como mucho cada 15 s, y una sola vez cuando vuelve a responder.
    """
    diag = e.setdefault("diag", {})
    label = _live_label(e)
    slot = i18n.tr(slot)
    if ok:
        prev = diag.pop(slot, None)
        if prev and prev.get("logged"):
            print(i18n.tr("[i] Visor en directo ({label}): {slot} vuelve a responder tras "
                         "{fails} fallo(s)",
                         label=label, slot=slot, fails=prev.get('fails', 1)))
        return
    st = diag.get(slot)
    if st is None:
        st = {"fails": 0, "last": 0.0, "logged": False}
        diag[slot] = st
    st["fails"] = int(st.get("fails", 0)) + 1
    t = time.time() if now is None else now
    if not st.get("logged") or t - float(st.get("last", 0.0)) >= 15.0:
        st["logged"] = True
        st["last"] = t
        extra = i18n.tr(" (fallo nº {n})", n=st["fails"]) if st["fails"] > 1 else ""
        print(i18n.tr("[!] Visor en directo ({label}): fallo en {slot}: {detail}{extra}",
                      label=label, slot=slot,
                      detail=detail or i18n.tr("motivo desconocido"), extra=extra))


class LiveSegmentCache:
    """Cache of recently downloaded live segments for one viewer proxy token.

    Chaturbate's LL-HLS CDN expires segments within ~10 s. hls.js starts a few seconds
    behind the live edge, so fetching each segment on demand when the player asks for it
    can hit HTTP 410 after a small network delay; a missing segment on only one track
    leaves a hole that shifts audio/video out of sync. Prefetching segments as soon as
    they appear in the playlist and serving them from here avoids that.
    """

    def __init__(self, max_entries: int = 20, max_bytes: int = 24 * 1024 * 1024) -> None:
        self.max_entries = int(max_entries)
        self.max_bytes = int(max_bytes)
        self._items: OrderedDict[str, dict] = OrderedDict()
        self._bytes = 0

    @property
    def nbytes(self) -> int:
        return self._bytes

    def __len__(self) -> int:
        return len(self._items)

    def get(self, url: str) -> dict | None:
        item = self._items.get(url)
        if item is not None:
            self._items.move_to_end(url)
        return item

    def put(self, url: str, data: bytes, ctype: str = "application/octet-stream") -> None:
        raw = bytes(data) if data else b""
        if not raw or len(raw) > self.max_bytes:
            return
        old = self._items.pop(url, None)
        if old is not None:
            self._bytes -= len(old["data"])
        self._items[url] = {"data": raw, "ctype": ctype or "application/octet-stream"}
        self._bytes += len(raw)
        while self._items and (len(self._items) > self.max_entries or self._bytes > self.max_bytes):
            _, dropped = self._items.popitem(last=False)
            self._bytes -= len(dropped["data"])


def _remux_tail(r: dict, limit: int = 240) -> str:
    """Últimas líneas del registro de ffmpeg del visor, para explicar por qué falló."""
    log = r.get("log")
    path = Path(str(getattr(log, "name", "") or ""))
    if not path.is_file():
        return i18n.tr("sin registro de ffmpeg")
    try:
        data = path.read_bytes()[-4096:]
    except OSError:
        return i18n.tr("sin registro de ffmpeg")
    text = " ".join(data.decode("utf-8", errors="replace").split())
    return text[-limit:] if text else i18n.tr("sin errores en el registro de ffmpeg")


def _proxy_matches_session(entry: dict, live_urls: dict, session_dirs: dict) -> bool:
    """True si el proxy del visor sigue perteneciendo a la grabación activa actual."""
    if not isinstance(entry, dict):
        return False
    key = str(entry.get("key") or "")
    if not key or key not in live_urls:
        return False
    sdir = session_dirs.get(key)
    if not sdir:
        return False
    session = str(entry.get("session") or "")
    return not session or Path(sdir).name == session


async def _stop_remux_entry(r: dict) -> None:
    """Detiene el ffmpeg del visor y espera a que suelte sus archivos antes de borrar.

    El servidor loopback de la lista validada se cierra siempre en el `finally`, aunque la
    espera del proceso se cancele, para que no quede vivo tras el remux ni tras un fallo.
    """
    try:
        feed = r.get("feed")
        if feed is not None and not feed.done():
            feed.cancel()
            with contextlib.suppress(BaseException):
                await feed
        proc = r.get("proc")
        if proc is not None and getattr(proc, "returncode", None) is None:
            with contextlib.suppress(Exception):
                proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except Exception:
                with contextlib.suppress(Exception):
                    proc.kill()
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(proc.wait(), timeout=5.0)
    finally:
        playlist_cm = r.get("playlist_cm")
        if playlist_cm is not None:
            with contextlib.suppress(Exception):
                playlist_cm.__exit__(None, None, None)
            r["playlist_cm"] = None
        log = r.get("log")
        if log is not None:
            with contextlib.suppress(Exception):
                log.close()
            r["log"] = None
    await asyncio.to_thread(shutil.rmtree, r["dir"], ignore_errors=True)


def _finite_segments_enabled(conn) -> bool:
    """Solo los CDN que exigen huella TLS de navegador sirven segmentos finitos cacheables."""
    return bool(getattr(conn, "media_needs_browser_tls", False))


def _canonical_segment_key(stream_id: str, playlist_base: str, seq: int | None, url: str) -> str:
    """Clave estable de un segmento: secuencia/ruta, nunca el token firmado que rota."""
    base_path = urlparse(playlist_base).path or "/"
    if seq is not None:
        return f"{stream_id}|{base_path}|seq:{seq}"
    return f"{stream_id}|{urlparse(url).path}"


def _segment_payload_ok(data: bytes, ctype: str = "") -> bool:
    """Rechaza HTML/errores y cuerpos vacíos antes de guardar un segmento en la caché."""
    if not data or len(data) < 100:
        return False
    low = (ctype or "").lower()
    if "html" in low or "text" in low:
        return False
    head = data[:256].lower()
    if b"<!doctype" in head[:64] or b"<html" in head[:64]:
        return False
    if b"#extm3u" in head[:32]:
        return False
    if data[0] == 0x47:
        return True
    return any(tag in head for tag in (b"ftyp", b"styp", b"moof", b"sidx", b"mdat"))


@web.middleware
async def lang_guard(request: web.Request, handler):
    """Idioma de la petición: cabecera X-SR-Lang (la app) o ?lang= (eventos SSE).

    Sin ninguno se usa el idioma general del motor, que la app fija con /api/lang.
    """
    token = i18n.set_request_language(
        request.headers.get("X-SR-Lang") or request.query.get("lang")
    )
    try:
        return await handler(request)
    finally:
        i18n.reset_request_language(token)


@web.middleware
async def auth_guard(request: web.Request, handler):
    """Token de proceso: ninguna ruta salvo las públicas responde sin él."""
    if request.method == "OPTIONS":
        return await handler(request)
    path = request.path
    if path == "/" and request.method == "GET":
        # El panel es HTML: se abre una vez y deja la cookie para el resto de peticiones
        # (imágenes, miniaturas y formularios del mismo origen). Sin token solo se permite
        # desde el propio equipo y con un Host de loopback: así un dominio con DNS rebinding
        # (evil.com:8085 -> 127.0.0.1) no recibe la cookie, ni un proxy inverso local.
        local_panel = _client_is_local(request) and _host_is_loopback(request)
        if local_panel or auth.matches(auth.from_request(request)):
            resp = await handler(request)
            resp.set_cookie(auth.cookie_name(), auth.current(), httponly=True,
                            samesite="Strict", secure=request.scheme == "https", path="/")
            return resp
        raise web.HTTPFound("/login")
    if path in _PUBLIC_PATHS or path.startswith(_PUBLIC_PREFIXES):
        return await handler(request)
    if auth.matches(auth.from_request(request)):
        return await handler(request)
    raise web.HTTPUnauthorized(text=i18n.tr("Token del motor requerido"))


@web.middleware
async def origin_guard(request: web.Request, handler):
    origin = _origin_of_request(request)
    protected = request.path.startswith(_PROTECTED_PREFIXES)
    safe_method = request.method in ("GET", "HEAD", "OPTIONS")
    foreign = bool(origin) and origin not in ALLOWED_ORIGINS and not _same_origin(request, origin)
    if not safe_method:
        if foreign:
            raise web.HTTPForbidden(text=i18n.tr("Origen no permitido"))
        # Una petición con cookie del panel debe venir de una página del propio panel:
        # sin Origin/Referer no se puede distinguir de un CSRF y se rechaza.
        has_token = bool(request.headers.get("X-SR-Token") or request.query.get("token"))
        if not origin and request.cookies.get(auth.cookie_name()) and not has_token:
            raise web.HTTPForbidden(text=i18n.tr("Origen no permitido"))
    elif protected and foreign and request.path.startswith("/api/"):
        raise web.HTTPForbidden(text=i18n.tr("Origen no permitido"))
    if request.method == "OPTIONS" and protected:
        resp = web.Response(status=204)
    else:
        resp = await handler(request)
    if protected:
        # En respuestas ya preparadas (streaming) esto no llega al cliente: esos handlers
        # añaden las cabeceras con _cors_headers() antes de prepare().
        for k, v in _cors_headers(request).items():
            resp.headers.setdefault(k, v)
    return resp


def _easy_part_key_file(video: Path, part: int) -> Path | None:
    """Clave de un tramo EasyStream según `parts.json` (null explícito = sin clave)."""
    manifest = video / "parts.json"
    entry: dict | None = None
    try:
        doc = json.loads(manifest.read_text(encoding="utf-8"))
        items = doc.get("parts") if isinstance(doc, dict) else None
    except (OSError, ValueError, TypeError):
        items = None
    for item in items or []:
        if not isinstance(item, dict):
            continue
        init = str(item.get("init") or "")
        try:
            prefix = int(init[:6])
        except ValueError:
            continue
        if prefix == part or (part == 0 and init == "000000_init.mp4"):
            entry = item
    if entry is not None and "key" in entry:
        key_name = entry.get("key")
        if not key_name:
            return None
        cand = video / str(key_name)
        return cand if cand.is_file() else None
    if part:
        cand = video / f"{part:06d}_key.bin"
        if cand.is_file():
            return cand
    cand = video / "000000_key.bin"
    return cand if cand.is_file() else None


async def _feed_easy(proc, video: Path, spawn=None) -> None:
    """Pasa al ffmpeg los fragmentos cifrados que la grabación EasyStream va dejando.

    Empieza cerca del final (no recorre horas de grabación antes de llegar al directo),
    salta huecos de numeración y cachea parts.json para no leerlo en cada fragmento.
    Si la emisión cambia de formato a mitad (otra capa o resolución), ffmpeg no admite
    un segundo `moov` dentro del mismo flujo: se cierra ese proceso y `spawn` arranca
    otro con el inicio del tramo nuevo, continuando la numeración del HLS.
    """
    tail_margin = 30  # ~60 s con ficheros de 2 s

    def _fragment_numbers() -> list[int]:
        numbers: list[int] = []
        try:
            for path in video.glob("*.m4s"):
                try:
                    numbers.append(int(path.stem))
                except ValueError:
                    continue
        except OSError:
            pass
        numbers.sort()
        return numbers

    parts_cache: list[dict] = []
    parts_checked = 0.0

    async def refresh_parts() -> None:
        nonlocal parts_cache, parts_checked

        def _read() -> list[dict]:
            manifest = video / "parts.json"
            if not manifest.exists():
                return []
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                return data.get("parts") or [] if isinstance(data, dict) else []
            except (OSError, ValueError, AttributeError, TypeError):
                return []

        parts_cache = await asyncio.to_thread(_read)
        parts_checked = time.monotonic()

    async def part_of(number: int) -> int:
        if time.monotonic() - parts_checked >= 2.0:
            await refresh_parts()
        chosen = 0
        for item in parts_cache:
            if not isinstance(item, dict):
                continue
            try:
                if int(item.get("first") or 0) <= number:
                    chosen = int(str(item.get("init") or "000000_init.mp4")[:6])
            except (TypeError, ValueError):
                continue
        return chosen

    def _next_existing(after: int) -> int | None:
        best: int | None = None
        try:
            for path in video.glob("*.m4s"):
                try:
                    number = int(path.stem)
                except ValueError:
                    continue
                if number > after and (best is None or number < best):
                    best = number
        except OSError:
            pass
        return best

    async def write_init(current: int) -> None:
        init = video / (f"{current:06d}_init.mp4" if current else "000000_init.mp4")
        for _ in range(50):
            if init.exists():
                break
            await asyncio.sleep(0.2)
        if init.exists():
            proc.stdin.write(await asyncio.to_thread(init.read_bytes))
            await proc.stdin.drain()

    try:
        numbers = await asyncio.to_thread(_fragment_numbers)
        n = max(0, numbers[-1] - tail_margin) if numbers else 0
        current = 0
        await write_init(0)
        while proc.returncode is None:
            frag = video / f"{n + 1:06d}.m4s"
            if not frag.exists():
                nxt = await asyncio.to_thread(_next_existing, n + 1)
                if nxt is None:
                    await asyncio.sleep(0.3)
                    continue
                n = nxt - 1
                continue
            if spawn is not None:
                wanted = await part_of(n + 1)
                if wanted != current:
                    with contextlib.suppress(Exception):
                        proc.stdin.close()
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(proc.wait(), timeout=10)
                    if proc.returncode is None:
                        with contextlib.suppress(Exception):
                            proc.kill()
                    proc = await spawn(wanted)
                    current = wanted
                    await write_init(wanted)
                    continue
            proc.stdin.write(await asyncio.to_thread(frag.read_bytes))
            await proc.stdin.drain()
            n += 1
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    finally:
        with contextlib.suppress(Exception):
            proc.stdin.close()


def _remux_finished(r: dict) -> bool:
    """True si el ffmpeg del visor murió y no hay un reemplazo EasyStream en curso.

    `_feed_easy` cambia `r['proc']` al cambiar de parte: entre que el ffmpeg viejo sale
    y `spawn` asigna el nuevo, el proceso muerto no significa que el remux haya acabado.
    Solo se da por terminado cuando el feed también ha terminado.
    """
    proc = r.get("proc")
    if proc is None or getattr(proc, "returncode", None) is None:
        return False
    feed = r.get("feed")
    return feed is None or feed.done()


async def _reap_remux(rkey: tuple[str, str], r: dict, remuxes: dict,
                      session_mgr, poll: float = 5.0) -> None:
    """Cierra el ffmpeg cuando el visor deja de pedir la lista o cambia la sesión.

    También cierra en cuanto el proceso ffmpeg termina (aunque sea un visor corto o un
    fallo) para liberar el servidor loopback con token sin esperar el reap de 600 s.
    """
    while True:
        await asyncio.sleep(poll)
        if _remux_finished(r):
            break
        idle = time.time() - r["last_seen"]
        key, session = rkey
        sdir = session_mgr.session_dirs.get(key)
        alive = (
            key in session_mgr.live_urls
            and sdir is not None
            and (not session or Path(sdir).name == session)
        )
        if not alive or idle > 600:
            break
    if remuxes.get(rkey) is r:
        remuxes.pop(rkey, None)
    await _stop_remux_entry(r)


async def _cached_bins(cache: dict, ff_key: str, resolver) -> tuple[str, str]:
    if cache["key"] != ff_key or cache["value"] is None:
        value = await asyncio.to_thread(resolver)
        cache["key"] = ff_key
        cache["value"] = value
    return cache["value"]


def register_api(
    app: web.Application,
    config_mgr: ConfigManager,
    session_mgr: SessionManager,
    render_queue: asyncio.Queue,
    post: Any | None = None,
) -> None:
    auth.load_or_create(config_mgr)
    app.middlewares.append(lang_guard)
    app.middlewares.append(auth_guard)
    app.middlewares.append(origin_guard)
    listeners: set[asyncio.Queue] = set()
    closing = asyncio.Event()  # al cerrar el motor, se cortan las conexiones de eventos
    state_task: list[asyncio.Task | None] = [None]
    latest_state: list[str] = [""]
    cfg_reload_at: list[float] = [0.0]
    bins_cache: dict = {"key": None, "value": None}
    disk_free_cache: dict[str, tuple[float, float | None]] = {}

    def broadcast(event: str, data: Any) -> None:
        for q in list(listeners):
            try:
                q.put_nowait((event, data))
            except asyncio.QueueFull:
                pass

    loop_ref: list[asyncio.AbstractEventLoop] = []

    def on_notify(title: str, message: str, target: str | None = None) -> None:
        # puede llamarse desde otros hilos: se pasa al bucle de asyncio
        payload = {"title": title, "message": message, "target": target, "time": time.time()}
        if loop_ref:
            loop_ref[0].call_soon_threadsafe(broadcast, "notify", payload)

    session_mgr.notify_listeners.append(on_notify)

    async def _on_startup(_app):
        loop_ref.append(asyncio.get_running_loop())
        state_task[0] = asyncio.create_task(_state_producer())

    async def _on_cleanup(_app):
        closing.set()
        task = state_task[0]
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app.on_startup.append(_on_startup)
    app.on_cleanup.append(_on_cleanup)

    # ------------------------------------------------------------------ estado
    _hist_paths: dict[str, str | None] = {}

    async def build_state() -> dict:
        # Una sola recarga cada 10 s: el estado se pide cada 1,5 s y leer el YAML cada vez
        # no aporta nada (los cambios propios ya están en memoria).
        now_mono = time.monotonic()
        if now_mono - cfg_reload_at[0] >= 10:
            cfg_reload_at[0] = now_mono
            config_mgr.reload()
        paths = config_mgr.data["paths"]
        st = config_mgr.data["settings"]
        temp_root = Path(paths["temp_dir"])
        output_dir = Path(paths["output_dir"])
        wp._OUTPUT_DIR_FOR_HISTORY[:] = [output_dir]

        def _resolve_bins() -> tuple[str, str]:
            ff = wp._resolve_ffmpeg_bin(config_mgr)
            return ff, wp._resolve_ffprobe_bin(ff)

        ff_key = str(paths.get("ffmpeg_path") or "")
        ffmpeg_bin, ffprobe_bin = await _cached_bins(bins_cache, ff_key, _resolve_bins)
        active_keys = [k for k, t in session_mgr.active_sessions.items() if not t.done()]
        bucket = int(time.time() // 20)

        # Grabaciones en curso + miniaturas
        rows = await asyncio.to_thread(wp._collect_active_sessions, temp_root, session_mgr, ffprobe_bin)
        # La miniatura se extrae en segundo plano y se usa la que ya exista: esperarla aquí
        # (una por sesión, cada una con ffmpeg) dejaba /api/state en más de un minuto con
        # muchas grabaciones, y la app parecía congelada.
        def _thumb_info() -> dict[str, tuple[Path | None, float]]:
            info: dict[str, tuple[Path | None, float]] = {}
            for r in rows:
                thumb = wp.session_thumb_path(temp_root, r["name"])
                mtime = 0.0
                if thumb is not None:
                    try:
                        mtime = thumb.stat().st_mtime
                    except OSError:
                        thumb = None
                info[r["name"]] = (thumb, mtime)
            return info

        thumb_info = await asyncio.to_thread(_thumb_info)
        thumb_by_session = {name: item[0] for name, item in thumb_info.items()}
        thumb_mtimes = {name: item[1] for name, item in thumb_info.items()}
        # Primero las sesiones sin miniatura o con la más antigua: si hay muchas grabaciones,
        # recorrer siempre en orden alfabético dejaba a las últimas sin turno.
        for r in wp.order_thumb_candidates(rows, thumb_mtimes):
            wp.schedule_session_thumb(temp_root, r["name"], ffmpeg_bin,
                                      session_dir=Path(r["dir"]) if r.get("dir") else None)
        active = []
        for r in rows:
            t = thumb_by_session.get(r["name"])
            url = f"/thumb/{wp.quote(r['name'])}?t={bucket}" if t is not None else None
            active.append({
                "name": r["name"], "media": r["media"], "mb": float(r["mb"]),
                "age": round(r["age"], 1), "thumb": url,
                "resolution": r.get("resolution"),
            })

        # Modelos
        def _load_store() -> tuple[Any, dict]:
            store = models_store.get_store()
            store.reload_if_changed()
            return store, auto_tags.load()

        store, auto = await asyncio.to_thread(_load_store)
        import main as _main
        runtime_connectors = _main.RUNTIME.get("connectors") or {}
        models = []
        for m in store.all():
            key = m.key
            state = wp._model_state(session_mgr, key, active_keys)
            thumb = None
            if state == "Grabando":
                latest = wp._find_latest_session_for_model(rows, m.platform, m.username)
                if latest and thumb_by_session.get(latest) is not None:
                    thumb = f"/thumb/{wp.quote(latest)}?t={bucket}"
            viewers = None
            if state in ("Grabando", "En espera (límite)", "No grabable"):
                connector = runtime_connectors.get(str(m.platform).lower())
                counts = getattr(connector, "viewer_counts", None)
                if isinstance(counts, dict):
                    value = counts.get(str(m.username).lower())
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        viewers = max(0, int(value))
            models.append({
                "key": key, "platform": m.platform, "user": m.username, "source": "models.db",
                "state": state, "paused": not m.enabled, "notify": m.notify,
                "focus": key in session_mgr.state.focus_models,
                "priority": m.priority,
                "auto_tags": auto.get(key.lower(), []),
                "settings": m.settings,
                "reason": i18n.tr(reason) if (reason := session_mgr.unrecordable.get(key)) else None,
                "thumb": thumb,
                "viewers": viewers,
            })

        # Render
        total_q, items = await wp._extract_nvenc_progress(
            session_mgr, render_queue, temp_root, ffprobe_bin, post=post)
        # Ruta de cada vídeo del historial: se calcula una vez y en otro hilo (el disco de
        # grabaciones puede ser mecánico y tardar segundos en responder mientras escribe)
        hist = list(session_mgr.render_history)
        missing = [h.get("path") for h in hist if h.get("path") and h.get("path") not in _hist_paths]
        if missing:
            # No comprobar la existencia en disco aquí: si la unidad de grabaciones está
            # saturada o desconectada, el primer /api/state se quedaba minutos en
            # "Conectando…". El reproductor validará la ruta al abrir el vídeo.
            found = await asyncio.to_thread(
                lambda: {p: wp._history_rel_path(p, check_exists=False) for p in missing}
            )
            _hist_paths.update(found)
        history = [{**{k: v for k, v in h.items() if k != "path"}, "p": _hist_paths.get(h.get("path"))} for h in hist]
        try:
            def _pending_merges() -> list[dict]:
                busy = wp.busy_model_keys(session_mgr, render_queue, temp_root)
                return wp.pending_merge_candidates(
                    temp_root / ".render_candidates.json",
                    busy_models=busy,
                    gap_minutes=float(st.get("merge_gap_minutes", 10)),
                    check_exists=False,
                )
            pending_merge_list = await asyncio.to_thread(_pending_merges)
        except Exception:
            pending_merge_list = []
        pending_merge = len(pending_merge_list)
        pending_merge_items = []
        for c in pending_merge_list:
            rem = c.get("remaining")
            pending_merge_items.append({
                "name": c.get("session") or Path(str(c.get("path") or "")).stem,
                "user": c.get("username") or "",
                "platform": c.get("platform") or "",
                "remaining": round(float(rem)) if rem is not None else None,
            })

        # Disco (el espacio libre se refresca cada 5 s: consultarlo cada 1,5 s no aporta y
        # en unidades de red o mecánicas puede tardar)
        paused_until = session_mgr.watch_paused_until if session_mgr.is_watch_paused() else None
        min_free = float(st.get("min_free_gb", 20))
        disks, seen_drives = [], set()
        for label, key in (("Grabaciones", "output_dir"), ("Temporales", "temp_dir")):
            path = paths.get(key)
            drive = system_utils.drive_label(path) if path else None
            if not path or drive in seen_drives:
                continue
            seen_drives.add(drive)
            now_mono = time.monotonic()
            cached_free = disk_free_cache.get(path)
            if cached_free and now_mono - cached_free[0] < 5.0:
                gb = cached_free[1]
            else:
                gb = await asyncio.to_thread(system_utils.free_gb, path)  # el disco puede tardar si está ocupado
                if len(disk_free_cache) > 32:
                    disk_free_cache.clear()
                disk_free_cache[path] = (now_mono, gb)
            level = "ok" if gb is None else ("low" if min_free > 0 and gb < min_free else ("warn" if gb < min_free * 2 else "ok"))
            disks.append({"drive": drive, "label": i18n.tr(label), "free_gb": gb, "level": level})

        return {
            "recording": {
                "enabled": bool(session_mgr.recording_enabled),
                "paused_until": paused_until,
                "active_count": len(active_keys),
                "total_models": len(models),
                "focus": sorted(session_mgr.state.focus_models),
                "limit": int(float(st.get("max_concurrent_recordings", 0) or 0)),
                "waiting": len(getattr(session_mgr, "waiting_limit", ())),
                "disk_warning": i18n.tr(session_mgr.disk_warning) if session_mgr.disk_warning else None,
                "schedule_paused": i18n.tr(schedule) if (schedule := getattr(session_mgr, "schedule_paused", None)) else None,
            },
            "active": active,
            "models": models,
            "render": {
                "queue_count": total_q,
                "items": items,
                "history": history,
                "pending_merge": pending_merge,
                "pending_merge_items": pending_merge_items,
                "merge_gap_minutes": float(st.get("merge_gap_minutes", 10)),
                "min_recording_seconds": float(st.get("min_recording_seconds", 0)),
            },
            "disks": disks,
            "log_errors": log_buffer.error_count(),
            "viewers_exact": bool(st.get("viewers_exact", False)),
        }

    async def _state_producer() -> None:
        """Calcula el estado una sola vez por ciclo y lo reparte a todas las conexiones."""
        last_json = ""
        while not closing.is_set():
            try:
                state_json = json.dumps(await build_state(), ensure_ascii=False, default=str)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                print(i18n.tr("[!] No se pudo preparar el estado: {exc}", exc=exc))
            else:
                if state_json != last_json:
                    last_json = state_json
                    latest_state[0] = state_json
                    for q in list(listeners):
                        with contextlib.suppress(asyncio.QueueFull):
                            q.put_nowait(("state", state_json))
            try:
                await asyncio.sleep(1.5)
            except asyncio.CancelledError:
                return

    async def get_state(request: web.Request) -> web.Response:
        return web.json_response(
            await build_state(),
            dumps=lambda data: json.dumps(data, ensure_ascii=False, default=str),
        )

    async def events(request: web.Request) -> web.StreamResponse:
        """Eventos en directo: 'state' cuando cambia algo y 'notify' para los avisos."""
        resp = web.StreamResponse(headers={
            "Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
            **_cors_headers(request),
        })
        await resp.prepare(request)
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        listeners.add(q)
        last_send = 0.0
        try:
            if latest_state[0]:
                await resp.write(f"event: state\ndata: {latest_state[0]}\n\n".encode("utf-8"))
                last_send = time.time()
            while not closing.is_set():
                try:
                    event, data = await asyncio.wait_for(q.get(), timeout=1.5)
                except asyncio.TimeoutError:
                    if time.time() - last_send > 15:
                        await resp.write(b": ping\n\n")  # mantiene viva la conexión
                        last_send = time.time()
                    continue
                if event == "bye":
                    break
                payload = data if event == "state" and isinstance(data, str) else json.dumps(
                    data, ensure_ascii=False, default=str)
                await resp.write(f"event: {event}\ndata: {payload}\n\n".encode("utf-8"))
                last_send = time.time()
        except (ConnectionResetError, asyncio.CancelledError, RuntimeError):
            pass
        finally:
            listeners.discard(q)
        return resp

    # ------------------------------------------------------------------ acciones
    async def login(request: web.Request) -> web.Response:
        """Formulario de acceso para cuando el panel se abre desde otra máquina."""
        error = ""
        if request.method == "POST":
            form = await request.post()
            if auth.matches(str(form.get("token") or "")):
                resp = web.HTTPFound("/")
                resp.set_cookie(auth.cookie_name(), auth.current(), httponly=True,
                                samesite="Strict", secure=request.scheme == "https", path="/")
                raise resp
            await asyncio.sleep(0.5)  # frena los intentos a ciegas
            error = f'<div class="error">{i18n.tr("Token incorrecto.")}</div>'
        return web.Response(text=_login_page(error), content_type="text/html")

    async def body(request: web.Request) -> dict:
        try:
            data = await request.json()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def ok(msg: str = "", **extra) -> web.Response:
        return web.json_response({"ok": True, "msg": msg, **extra})

    def fail(msg: str) -> web.Response:
        return web.json_response({"ok": False, "msg": msg})

    async def recording(request: web.Request) -> web.Response:
        d = await body(request)
        action = d.get("action")
        if action == "start":
            session_mgr.start_recording()
            print(i18n.tr("[~] Vigilancia y grabación INICIADAS desde la app."))
            return ok(i18n.tr("Vigilancia y grabación iniciadas."))
        if action == "stop":
            n = session_mgr.active_count()
            session_mgr.stop_recording()
            print(i18n.tr("[~] Vigilancia y grabación DETENIDAS desde la app ({n} grabación(es) cortadas).",
                          n=n))
            if post is not None:
                try:
                    import main as _main
                    _main.schedule_postprocess(post, session_mgr, render_queue, config_mgr)
                except Exception:
                    pass
            return ok(i18n.tr("Vigilancia detenida.")
                       + (i18n.tr(" {n} grabación(es) cerrándose; pasarán a la cola de render.", n=n) if n else ""))
        if action == "pause":
            if not session_mgr.recording_enabled:
                return fail(i18n.tr("La vigilancia está detenida."))
            try:
                minutes = float(d.get("minutes", 30))
            except (TypeError, ValueError):
                minutes = 30.0
            minutes = max(1.0, min(24.0 * 60.0, minutes))
            until = session_mgr.pause_watching(minutes * 60.0)
            print(i18n.tr("[~] Vigilancia pausada temporalmente ({minutes} min); las grabaciones en curso siguen.",
                          minutes=int(minutes)))
            return ok(i18n.tr("Vigilancia pausada durante {minutes} min.", minutes=int(minutes)),
                      paused_until=until)
        if action == "resume":
            if not session_mgr.is_watch_paused():
                return ok(i18n.tr("La vigilancia ya está activa."), paused_until=None)
            session_mgr.resume_watching()
            print(i18n.tr("[~] Vigilancia reanudada."))
            return ok(i18n.tr("Vigilancia reanudada."), paused_until=None)
        return fail(i18n.tr("Acción desconocida."))

    async def model_action(request: web.Request) -> web.Response:
        d = await body(request)
        plat, user, action = str(d.get("platform", "")).strip(), str(d.get("username", "")).strip(), d.get("action")
        if action == "focus_clear":
            session_mgr.state.clear_focus()
            if getattr(session_mgr, "wake_event", None) is not None:
                session_mgr.wake_event.set()
            return ok(i18n.tr("Modo solo desactivado: se vuelven a vigilar todos."))
        if not plat or not user:
            return fail(i18n.tr("Falta la plataforma o el usuario."))
        key = f"{plat.lower()}::{user.lower()}"
        if action == "pause":
            paused = not models_store.get_store().toggle_enabled(key)
            stopped = await session_mgr.stop_session(user, plat, reason="paused") if paused else False
            # Al reanudar: que se compruebe ya, sin esperar al intervalo de vigilancia
            session_mgr.wake_event.set()
            if paused:
                tail = i18n.tr(" Se detuvo su grabación y se está renderizando.") if stopped else ""
                return ok(i18n.tr("{user} ({plat}) pausado.{tail}", user=user, plat=plat, tail=tail), paused=True, stopped=stopped)
            return ok(i18n.tr("{user} ({plat}) se vuelve a vigilar.", user=user, plat=plat), paused=False)
        if action == "focus":
            on = session_mgr.state.toggle_focus(key)
            if getattr(session_mgr, "wake_event", None) is not None:
                session_mgr.wake_event.set()
            n = len(session_mgr.state.focus_models)
            if on:
                return ok(i18n.tr("Modo solo: se vigila únicamente a {user}", user=user)
                          + (i18n.tr(" y {n} más.", n=n - 1) if n > 1 else "."), focus=on)
            return ok(i18n.tr("{user} sale del modo solo.", user=user)
                      + ("" if n else i18n.tr(" Se vuelven a vigilar todos.")), focus=on)
        if action == "priority":
            try:
                v = models_store.get_store().set_priority(key, int(d.get("value", 1)))
            except (TypeError, ValueError):
                return fail(i18n.tr("Prioridad no válida."))
            if getattr(session_mgr, "wake_event", None) is not None:
                session_mgr.wake_event.set()
            label = i18n.tr({2: "alta", 1: "normal", 0: "baja"}[v])
            return ok(i18n.tr("{user}: prioridad {label}.", user=user, label=label), priority=v)
        if action == "notify":
            on = models_store.get_store().toggle_notify(key)
            return ok(i18n.tr("Te avisaré cuando {user} ({plat}) se conecte.", user=user, plat=plat) if on
                      else i18n.tr("Aviso desactivado para {user}.", user=user), notify=on)
        if action == "settings":
            raw = d.get("settings")
            if not isinstance(raw, dict):
                return fail(i18n.tr("Ajustes no válidos."))
            model = models_store.get_store().set_settings(key, raw)
            if model is None:
                return fail(i18n.tr("No se encontró {user} ({plat}) en la lista.", user=user, plat=plat))
            return ok(i18n.tr("Ajustes de {user} guardados.", user=user), settings=model.settings)
        if action == "remove":
            removed = wp._remove_model_everywhere(plat, user)
            session_mgr.state.forget(key)
            if not removed:
                return fail(i18n.tr("No se encontró {user} ({plat}) en la lista.", user=user, plat=plat))
            return ok(i18n.tr("Quitado {user} ({plat}) de {where}.", user=user, plat=plat, where=" y ".join(removed)))
        return fail(i18n.tr("Acción desconocida."))

    async def model_add(request: web.Request) -> web.Response:
        d = await body(request)
        raw = str(d.get("raw", "")).strip()
        fallback = str(d.get("platform", "Chaturbate")).strip() or "Chaturbate"
        if not raw:
            return fail(i18n.tr("Introduce un enlace o nombre de usuario."))
        parsed = wp._parse_url_fn()(raw) if ("." in raw or "/" in raw) else (fallback, raw.lstrip("@"))
        if not parsed or not parsed[1]:
            return fail(i18n.tr("No se pudo interpretar la plataforma o el usuario."))
        plat, user = parsed[0].strip(), parsed[1].strip()
        existing = wp._find_existing_entry(plat, user)
        if existing:
            return fail(i18n.tr("{user} ({plat}) ya está en {existing}.", user=user, plat=plat, existing=existing))
        try:
            models_store.get_store().add(plat, user)
        except ValueError as exc:
            return fail(str(exc))
        # Con el modo solo activo y el ajuste puesto, la modelo nueva entra directamente
        # (si no, habría que buscarla y añadirla a mano para que se vigile).
        focused = False
        if bool(config_mgr.data["settings"].get("focus_new_models")) and session_mgr.state.focus_models:
            focused = session_mgr.state.add_focus(f"{plat.lower()}::{user.lower()}")
        session_mgr.wake_event.set()  # comprobarlo ya, sin esperar al intervalo
        return ok(i18n.tr("Añadido {user} ({plat}).", user=user, plat=plat)
                  + (i18n.tr(" En modo solo.") if focused else ""))

    async def models_export(request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "yaml": models_store.get_store().export_yaml()})

    async def models_import(request: web.Request) -> web.Response:
        d = await body(request)
        text = str(d.get("yaml", "")).strip()
        if not text:
            return fail(i18n.tr("Pega una lista de modelos."))
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            return fail(i18n.tr("No se pudo leer el YAML: {exc}", exc=exc))
        if not isinstance(data, (dict, list)):
            return fail(i18n.tr("El texto no parece una lista de modelos."))
        added, skipped = models_store.get_store().import_models(data)
        if added:
            session_mgr.wake_event.set()
        return ok(
            i18n.tr("Añadidos {added} modelo(s).", added=added)
            + (i18n.tr(" {skipped} ya estaban y no se tocaron.", skipped=skipped) if skipped else ""),
            added=added, skipped=skipped,
        )

    async def recover_temp(request: web.Request) -> web.Response:
        added = await wp.recover_orphan_temp_sessions(config_mgr, session_mgr, render_queue, idle_seconds=5.0)
        return ok(i18n.tr("Encoladas {n} sesiones para renderizar.", n=len(added)) if added
                  else i18n.tr("No hay sesiones temporales pendientes."))

    async def get_settings(request: web.Request) -> web.Response:
        config_mgr.reload()
        ffmpeg = await asyncio.to_thread(wp._resolve_ffmpeg_bin, config_mgr)
        gpu = dict(await asyncio.to_thread(hwaccel.describe, ffmpeg))
        try:
            codec = str(config_mgr.data["settings"].get("video_codec", "h264")).lower()
            options = await asyncio.to_thread(encoders.candidates, ffmpeg, codec)
            primary = options[0][0] if options else ""
            gpu["encoder"] = (
                encoders.label(primary) if primary and encoders.family(primary) != "cpu" else ""
            )
        except Exception:
            gpu["encoder"] = ""
        return web.json_response({
            "settings": config_mgr.data["settings"],
            "paths": config_mgr.data["paths"],
            "codecs": list(CODECS.keys()),
            "ffmpeg_bundled": bundled_ffmpeg(),
            "gpu": gpu,
        })

    async def post_settings(request: web.Request) -> web.Response:
        d = await body(request)
        # JSON -> mapping de formulario: las casillas falsas no se envían
        form = {k: v for k, v in d.items() if v is not False and v is not None}
        msg, warnings = wp.apply_settings_mapping(config_mgr, form, manage_autostart=False)
        return web.json_response({"ok": not warnings, "msg": msg, "warnings": warnings})

    async def notify_test(request: web.Request) -> web.Response:
        session_mgr.notify("StreamRecorder", i18n.tr("Así se verán los avisos."))
        return ok(i18n.tr("Aviso de prueba enviado."))

    async def build_diagnostics(app_version: str = "") -> dict:
        def _read_config():
            snapshot = config_mgr.reload()
            paths = snapshot.get("paths", {}) or {}
            settings = snapshot.get("settings", {}) or {}
            store = models_store.get_store()
            store.reload_if_changed()
            return paths, settings, store.all()

        paths, settings, models = await asyncio.to_thread(_read_config)
        active_keys = sorted(k for k, t in session_mgr.active_sessions.items() if not t.done())
        ffmpeg_bin = await asyncio.to_thread(wp._resolve_ffmpeg_bin, config_mgr)
        ffprobe_bin = await asyncio.to_thread(wp._resolve_ffprobe_bin, ffmpeg_bin)
        disks = []
        for key, label in (("output_dir", "Grabaciones"), ("temp_dir", "Temporales")):
            path = paths.get(key)
            if not path:
                continue
            gb = await asyncio.to_thread(system_utils.free_gb, path)
            disks.append({"label": label, "path": _redact_diag_path(path), "free_gb": gb})
        paused_until = session_mgr.watch_paused_until if session_mgr.is_watch_paused() else None
        lines = [
            f"{stamp} [{level}] {_redact_diag_text(text)}"
            for stamp, level, text in log_buffer.recent(500)
        ]
        errors, warnings = log_buffer.totals()
        return {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "app": {"version": app_version or None},
            "platform": {
                "system": _platform.platform(),
                "python": sys.version.split()[0],
                "machine": _platform.machine(),
            },
            "engine": {
                "data_dir": _redact_diag_path(Path.cwd()),
                "recording_enabled": bool(session_mgr.recording_enabled),
                "paused_until": paused_until,
                "active_count": len(active_keys),
                "active_sessions": [_redact_diag_text(k) for k in active_keys],
                "schedule_paused": getattr(session_mgr, "schedule_paused", None),
                "disk_warning": getattr(session_mgr, "disk_warning", None),
                "total_models": len(models),
                "enabled_models": sum(1 for m in models if m.enabled),
                "focus_models": sorted(session_mgr.state.focus_models),
                "render_queue": render_queue.qsize(),
                "render_progress": sorted(str(k) for k in getattr(session_mgr, "render_progress", {})),
            },
            "paths": {
                str(k): _redact_diag_path_value(v)
                for k, v in paths.items()
            },
            "ffmpeg": {
                "path": _redact_diag_path(ffmpeg_bin),
                "ffprobe": _redact_diag_path(ffprobe_bin),
                "bundled": bool(bundled_ffmpeg()),
            },
            "disks": disks,
            "settings": _redact_diagnostics_settings(settings),
            "logs": {
                "errors": errors,
                "warnings": warnings,
                "lines": lines,
            },
        }

    async def diagnostics(request: web.Request) -> web.Response:
        if request.method == "GET":
            return web.json_response(await build_diagnostics())
        d = await body(request)
        payload = await build_diagnostics(str(d.get("app_version") or ""))
        stamp = time.strftime("%Y%m%d-%H%M%S")
        folder = Path.cwd() / "diagnostics"

        def _write() -> Path:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"streamrecorder-diagnostics-{stamp}.json"
            suffix = 2
            while target.exists():
                target = folder / f"streamrecorder-diagnostics-{stamp}-{suffix}.json"
                suffix += 1
            write_json_atomic(target, payload, indent=2)
            return target.resolve()

        try:
            path = await asyncio.to_thread(_write)
        except OSError as exc:
            return fail(i18n.tr("No se pudo guardar el diagnóstico: {exc}", exc=exc))
        return ok(i18n.tr("Diagnóstico guardado en {path}", path=str(path)), path=str(path))

    async def get_log(request: web.Request) -> web.Response:
        # Por defecto se devuelve el búfer completo para que copiar el registro
        # no se quede a medias y los recuentos coincidan con lo mostrado.
        try:
            limit = max(1, min(log_buffer.MAX_LINES, int(request.query.get("limit", str(log_buffer.MAX_LINES)))))
        except ValueError:
            limit = log_buffer.MAX_LINES
        lines = [{"t": t, "level": lv, "text": tx} for t, lv, tx in reversed(log_buffer.recent(limit))]
        errors, warnings = log_buffer.totals()
        return web.json_response({"lines": lines, "errors": errors, "warnings": warnings})

    async def record_url(request: web.Request) -> web.Response:
        """Graba una URL pegada a mano (sala de una plataforma o lista HLS) como una sesión más."""
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        url = str(body.get("url") or "").strip()
        if not url:
            return web.json_response({"ok": False, "msg": i18n.tr("Pega una URL.")}, status=400)
        import main as _main
        fn = _main.RUNTIME.get("record_url")
        if not callable(fn):
            return web.json_response({"ok": False, "msg": i18n.tr("El motor todavía no está listo.")},
                                     status=503)
        return web.json_response(await fn(url, bool(body.get("wait"))))

    async def shutdown(request: web.Request) -> web.Response:
        """Cierre ordenado pedido por la app: cierra grabaciones (se encolan) y corta los renders."""
        import main as _main
        _main.RUNTIME["fast_exit"] = True
        closing.set()
        for r in list(remuxes.values()):
            with contextlib.suppress(Exception):
                await _stop_remux_entry(r)
        remuxes.clear()
        # Programar el cierre ANTES de avisar a los clientes: si una cola está llena, el aviso
        # falla y el motor debe apagarse igualmente.
        fn = _main.RUNTIME.get("request_shutdown")
        if callable(fn):
            asyncio.get_running_loop().call_later(0.2, fn)
        for q in list(listeners):
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(("bye", {}))  # despierta las conexiones de eventos para que terminen
        return ok(i18n.tr("Cerrando el motor."))

    live_proxies: OrderedDict[str, dict] = OrderedDict()  # token -> {connector, url, key, session, ...}
    live_prefetch_sem = asyncio.Semaphore(16)  # descargas de segmentos en segundo plano (todos los visores)
    remuxes: dict[tuple[str, str], dict] = {}  # (clave de modelo, sesión) -> ffmpeg del visor
    remux_locks: dict[tuple[str, str], asyncio.Lock] = {}
    viewer_seg_cache = LiveSegmentCache(max_entries=80, max_bytes=32 * 1024 * 1024)

    def _live_proxy_alive(e: dict | None) -> bool:
        return _proxy_matches_session(e or {}, session_mgr.live_urls, session_mgr.session_dirs)

    def _get_live_proxy(tok: str) -> dict | None:
        e = live_proxies.get(tok)
        if not _live_proxy_alive(e):
            return None
        live_proxies.move_to_end(tok)
        return e

    def _cancel_proxy_tasks(e: dict) -> None:
        tasks = e.get("seg_tasks") or {}
        for task in list(tasks.values()):
            if not task.done():
                task.cancel()
        tasks.clear()
        e.pop("seg_failed", None)

    def _put_live_proxy(tok: str, entry: dict) -> None:
        live_proxies[tok] = entry
        live_proxies.move_to_end(tok)
        while len(live_proxies) > 24:
            _, old = live_proxies.popitem(last=False)
            _cancel_proxy_tasks(old)

    def _remux_key(e: dict) -> tuple[str, str]:
        return (str(e.get("key") or ""), str(e.get("session") or ""))

    async def _refresh_live_proxy(e: dict) -> bool:
        """Pide un enlace nuevo para el visor cuando el CDN caduca la URL (403/404)."""
        if not _live_proxy_alive(e):
            return False
        key = str(e.get("key") or "")
        _plat, _, user = key.partition("::")
        conn = e["connector"]
        from platforms.base import _HostThrottle
        api_host = str(getattr(conn, "api_host", "") or "")
        if api_host and _HostThrottle.cooldown_remaining(api_host) > 0:
            return False
        lock = e.setdefault("url_lock", asyncio.Lock())
        async with lock:
            if time.time() - float(e.get("last_refresh", 0.0)) < 5.0:
                return False
            e["last_refresh"] = time.time()
            try:
                fresh = await asyncio.wait_for(conn.get_stream_url(user), timeout=12)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if _live_proxy_alive(e):
                    print(i18n.tr("[i] Visor en directo ({label}): no se pudo renovar el enlace ({exc})",
                                  label=_live_label(e), exc=exc))
                return False
            if not _live_proxy_alive(e):
                return False
            if not fresh or str(fresh).startswith("easystream://"):
                return False
            video_url, audio_url = fresh, None
            text, _why = await _fetch_playlist_result(conn, fresh)
            if not _live_proxy_alive(e):
                return False
            if not _is_hls_playlist(text):
                return False
            if "#EXT-X-STREAM-INF" in text:
                resolution = await conn._resolve_playlists(fresh, text)
                if not _live_proxy_alive(e):
                    return False
                if not resolution.ok and not resolution.video_url:
                    return False
                if resolution.video_url:
                    video_url = resolution.video_url
                if resolution.audio_url:
                    audio_url = resolution.audio_url
                if resolution.mouflon_secret:
                    e["mouflon_secret"] = resolution.mouflon_secret
            e["url"] = video_url
            e["audio"] = audio_url
            e["resolved"] = True
            e["url_version"] = int(e.get("url_version", 0)) + 1
            return True

    def _schedule_live_prefetch(e: dict, conn, segments: list[tuple[str, str]]) -> None:
        """Descarga en segundo plano los segmentos nuevos de la lista (solo CDN finitos).

        La caché y las tareas se indexan por clave canónica (secuencia/ruta), de modo que un
        token firmado nuevo para el mismo segmento no vuelve a descargarlo ni multiplica la
        memoria entre tokens. Los fallos tienen un pequeño cooldown para no reintentarlos
        en cada refresco de la lista.
        """
        if not _finite_segments_enabled(conn):
            return
        tasks: dict[str, asyncio.Task] = e.setdefault("seg_tasks", {})
        failed: dict[str, float] = e.setdefault("seg_failed", {})
        now = time.time()
        for key, until in list(failed.items()):
            if until <= now:
                failed.pop(key, None)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        async def fetch_one(url: str, key: str) -> None:
            async with live_prefetch_sem:
                if viewer_seg_cache.get(key) is not None:
                    return
                if failed.get(key, 0.0) > time.time():
                    return
                if not await _safe_remote_url(url):
                    return
                try:
                    status, ctype, data = await conn._media_fetch(
                        url, _live_headers(conn, url), timeout=20, lane="viewer"
                    )
                except asyncio.CancelledError:
                    raise
                except Exception:
                    failed[key] = time.time() + 5.0
                    return
                if status == 200 and _segment_payload_ok(data, ctype):
                    failed.pop(key, None)
                    viewer_seg_cache.put(key, data, ctype or "application/octet-stream")
                else:
                    failed[key] = time.time() + (15.0 if status in (403, 404, 410) else 5.0)

        for url, key in segments:
            if viewer_seg_cache.get(key) is not None or key in tasks:
                continue
            if failed.get(key, 0.0) > time.time():
                continue
            task = loop.create_task(fetch_one(url, key))
            tasks[key] = task

            def cleanup(done: asyncio.Task, k: str = key) -> None:
                if tasks.get(k) is done:
                    tasks.pop(k, None)

            task.add_done_callback(cleanup)

    def _proxy_urls(tok: str, playlist: str, base: str, origin: str) -> str:
        """Cambia las direcciones de la lista por las del proxy del motor.

        El navegador no puede poner cabeceras como Referer en un <video>, así que la lista,
        la clave y los segmentos los pide el motor, que sí las manda. Al mismo tiempo se
        precargan los segmentos nuevos por su clave canónica (secuencia/ruta) para no
        confundir un token firmado nuevo con un segmento nuevo.
        """
        import base64
        import re
        from urllib.parse import urljoin

        e = live_proxies[tok]
        allowed: dict[str, str] = e.setdefault("urls", {})
        prefetch: list[tuple[str, str]] = []
        stream_id = f"{e.get('key')}::{e.get('session')}"
        seq_match = re.search(r"^#EXT-X-MEDIA-SEQUENCE:(\d+)", playlist, re.MULTILINE)
        seq = int(seq_match.group(1)) if seq_match else None
        segment_index = 0

        def wrap(uri: str, ext: str, is_segment: bool = False) -> str:
            nonlocal segment_index
            # ffmpeg solo acepta segmentos con una extensión multimedia conocida: la del proxy
            # es fija aunque la real venga sin extensión.
            absolute = urljoin(base, uri)
            if is_segment:
                key = _canonical_segment_key(stream_id, base, seq + segment_index if seq is not None else None, absolute)
                segment_index += 1
                if ext == ".mp4":
                    prefetch.append((absolute, key))
            else:
                key = absolute
            allowed[absolute] = key
            if len(allowed) > 2000:
                allowed.pop(next(iter(allowed)))
            encoded = base64.urlsafe_b64encode(absolute.encode()).decode().rstrip("=")
            return f"{origin}/api/live/seg/{tok}/s{ext}?u={encoded}"

        out: list[str] = []
        for raw in playlist.splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith(("#EXT-X-KEY", "#EXT-X-MAP")):
                m = re.search(r'URI="([^"]+)"', line)
                if m:
                    ext = ".mp4" if line.startswith("#EXT-X-MAP") else ".bin"
                    line = line.replace(m.group(0), f'URI="{wrap(m.group(1), ext)}"')
                out.append(line)
            elif line.startswith("#"):
                out.append(line)
            else:
                out.append(wrap(line, ".mp4", is_segment=True))
        if prefetch:
            _schedule_live_prefetch(e, e.get("connector"), prefetch)
        return "\n".join(out) + "\n"

    async def _serve_media(request: web.Request, tok: str, track: str,
                           first_result: tuple[str, str, str] | None = None) -> web.Response:
        """Sirve una lista de medios (vídeo o audio) con sus enlaces pasados por el proxy."""
        e = _get_live_proxy(tok)
        if not e:
            raise web.HTTPNotFound()
        conn = e["connector"]
        slot = i18n.tr("lista de vídeo" if track == "video" else "lista de audio")
        last_why = ""
        attempts = 0
        failures = 0
        refreshed = 0
        seen_version = int(e.get("url_version", 0))
        initial = first_result if track == "video" else None
        for _ in range(15):  # al empezar puede dar el anuncio unos segundos
            attempts += 1
            if not _live_proxy_alive(e):
                # La grabación terminó mientras el visor seguía pidiendo la lista: no
                # insistir con la URL vieja ni registrar un fallo que ya no es de nadie.
                raise web.HTTPNotFound()
            url = e["url"] if track == "video" else e.get("audio")
            if not url:
                raise web.HTTPNotFound()
            if initial is not None and initial[0] == url:
                _, text, why = initial
                initial = None
            else:
                text, why = await _fetch_playlist_result(conn, url)
            if not _live_proxy_alive(e):
                raise web.HTTPNotFound()
            if not text:
                last_why = why
                if _live_playlist_expired(why) and refreshed < 2:
                    current = int(e.get("url_version", 0))
                    if current == seen_version:
                        await _refresh_live_proxy(e)
                        if not _live_proxy_alive(e):
                            raise web.HTTPNotFound()
                        current = int(e.get("url_version", 0))
                    if current != seen_version:
                        # El enlace caducó a mitad de visionado: se reintenta con el nuevo
                        # sin avisar de un fallo que el usuario no llega a ver.
                        refreshed += 1
                        seen_version = current
                        last_why = ""
                        continue
                _live_diag(e, slot, False, why)
                failures += 1
                if _live_playlist_should_abort(why, failures):
                    break
            elif not _is_hls_playlist(text):
                last_why = i18n.tr("la respuesta no es una lista HLS (#EXTM3U ausente)")
                _live_diag(e, slot, False, last_why)
                failures += 1
                if failures >= 3:
                    break
            else:
                if not await _hls_playlist_urls_allowed(text, url, validate=_safe_remote_url):
                    last_why = i18n.tr("la lista contiene un destino no permitido")
                    _live_diag(e, slot, False, last_why)
                    break
                failures = 0
                _live_diag(e, slot, True)
                if "#EXT-X-STREAM-INF" in text and track == "video":
                    # Lista maestra: pasar a la mejor variante y seguir con ella
                    resolution = await conn._resolve_playlists(url, text)
                    if resolution.mouflon_secret:
                        e["mouflon_secret"] = resolution.mouflon_secret
                    if resolution.video_url and resolution.video_url != url:
                        e["url"] = url = resolution.video_url
                    if resolution.audio_url:
                        e["audio"] = resolution.audio_url
                    if resolution.ok or resolution.video_url:
                        e["resolved"] = True
                    await asyncio.sleep(0.3)
                    continue
                out = conn.live_rewrite(text, url, e.get("mouflon_secret"))
                if out:
                    out = _proxy_urls(tok, out, url, request.url.origin())
                    return web.Response(text=out, content_type="application/vnd.apple.mpegurl",
                                        headers={"Cache-Control": "no-store"})
                # Anuncio previo o lista de medios aún incompleta: se espera al directo real.
            await asyncio.sleep(1)
        if attempts > 1:
            # Con un fallo HTTP inmediato ya lo ha registrado `_live_diag`; el resumen
            # solo aporta cuando se ha esperado al anuncio o reintentado varias veces.
            print(i18n.tr("[!] Visor en directo ({label}): no se pudo servir la {slot} tras "
                          "{n} intento(s) ({why})",
                          label=_live_label(e), slot=slot, n=attempts,
                          why=last_why or i18n.tr("sin lista de medios válida")))
        raise web.HTTPServiceUnavailable()

    async def live_hls(request: web.Request) -> web.Response:
        """Lista en directo: maestra (vídeo + audio) si la emisión trae pista de audio aparte."""
        tok = request.match_info["tok"]
        e = _get_live_proxy(tok)
        if not e:
            raise web.HTTPNotFound()
        first = await _resolve_live_playlist(e)
        if e.get("audio"):
            base = f"{request.url.origin()}/api/live/hls/{tok}"
            body = "\n".join([
                "#EXTM3U",
                "#EXT-X-VERSION:6",
                "#EXT-X-INDEPENDENT-SEGMENTS",
                f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Audio",DEFAULT=YES,AUTOSELECT=YES,URI="{base}/audio.m3u8"',
                '#EXT-X-STREAM-INF:BANDWIDTH=2000000,AUDIO="aud"',
                f"{base}/video.m3u8",
                "",
            ])
            return web.Response(text=body, content_type="application/vnd.apple.mpegurl",
                                headers={"Cache-Control": "no-store"})
        return await _serve_media(request, tok, "video", first_result=first)

    async def live_video(request: web.Request) -> web.Response:
        return await _serve_media(request, request.match_info["tok"], "video")

    async def live_audio(request: web.Request) -> web.Response:
        return await _serve_media(request, request.match_info["tok"], "audio")

    async def live_seg(request: web.Request) -> web.StreamResponse:
        """Reenvía un segmento (o la clave) del directo con las cabeceras de la plataforma.

        El segmento de AmateurTV es el directo entero y no termina nunca: se va pasando lo
        que llega y se corta cuando el reproductor se desconecta.
        """
        import base64
        e = _get_live_proxy(request.match_info["tok"])
        if not e:
            raise web.HTTPNotFound()
        try:
            raw = request.query.get("u", "")
            u = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        except (ValueError, UnicodeDecodeError):
            raise web.HTTPBadRequest()
        seg_key = e.get("urls", {}).get(u)
        if not seg_key:
            raise web.HTTPForbidden()
        cache = viewer_seg_cache
        item = cache.get(seg_key)
        if item:
            return web.Response(body=item["data"], headers={
                "Content-Type": item["ctype"],
                "Cache-Control": "no-store",
                **_cors_headers(request),
            })
        pending = (e.get("seg_tasks") or {}).get(seg_key)
        if pending is not None and not pending.done():
            # La precarga puede estar en curso: esperar un poco a que termine en vez de
            # pedir el mismo segmento dos veces (y arriesgarse a que ya haya caducado).
            try:
                await asyncio.wait_for(asyncio.shield(pending), timeout=8)
            except asyncio.TimeoutError:
                pass
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
            item = cache.get(seg_key)
            if item:
                return web.Response(body=item["data"], headers={
                    "Content-Type": item["ctype"],
                    "Cache-Control": "no-store",
                    **_cors_headers(request),
                })
        conn = e["connector"]
        seg = u.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1][:60] or i18n.tr("segmento")
        if _finite_segments_enabled(conn):
            # CDN que filtra por huella TLS (Chaturbate): el segmento es finito, se pide
            # entero con el cliente de navegador y se devuelve tal cual.
            try:
                if not await _safe_remote_url(u):
                    raise web.HTTPForbidden()
                status, ctype, data = await conn._media_fetch(
                    u, _live_headers(conn, u), timeout=30, lane="viewer"
                )
            except web.HTTPException as exc:
                _live_diag(e, "segmento", False,
                           f"{seg}: {i18n.tr('destino no permitido')}" if exc.status == 403
                           else f"{seg}: HTTP {exc.status}")
                raise
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                detail = str(exc).strip()
                _live_diag(e, "segmento", False,
                           f"{seg}: {type(exc).__name__}: {detail[:100]}")
                raise web.HTTPBadGateway()
            if status != 200:
                why = f"HTTP {status}" if status else i18n.tr("sin respuesta (red o tiempo de espera)")
                _live_diag(e, "segmento", False, f"{seg}: {why}")
                raise web.HTTPBadGateway()
            if not data or not _segment_payload_ok(data, ctype):
                _live_diag(e, "segmento", False, f"{seg}: {i18n.tr('respuesta vacía')}")
                raise web.HTTPBadGateway()
            _live_diag(e, "segmento", True)
            cache.put(seg_key, data, ctype or "application/octet-stream")
            return web.Response(body=data, headers={
                "Content-Type": ctype or "application/octet-stream",
                "Cache-Control": "no-store",
                **_cors_headers(request),
            })
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=60)
        try:
            async with _open_remote(conn, u, _live_headers(conn, u), timeout) as resp:
                if resp.status != 200:
                    why = _upstream_status_reason(resp.status)
                    _live_diag(e, "segmento", False, f"{seg}: {why}")
                    raise web.HTTPBadGateway()
                _live_diag(e, "segmento", True)
                response = web.StreamResponse(headers={
                    "Content-Type": resp.headers.get("Content-Type") or "application/octet-stream",
                    "Cache-Control": "no-store",
                    # El visor pide los segmentos con XHR desde otro origen (WebView de Tauri).
                    **_cors_headers(request),
                })
                try:
                    await response.prepare(request)
                except asyncio.CancelledError:
                    return response
                except Exception as exc:
                    if _is_client_disconnect(exc):
                        return response  # el reproductor cerró antes de empezar
                    raise
                try:
                    async for chunk in resp.content.iter_chunked(65536):
                        try:
                            await response.write(chunk)
                        except asyncio.CancelledError:
                            return response
                        except Exception as exc:
                            if _is_client_disconnect(exc):
                                return response  # desconexión normal del reproductor
                            return response
                except asyncio.CancelledError:
                    return response
                except Exception as exc:
                    if _is_client_disconnect(exc):
                        return response
                    # El CDN cortó el segmento a mitad: el reproductor verá el error y reintentará.
                    detail = f"{type(exc).__name__}: {str(exc)[:100]}"
                    _live_diag(e, "segmento", False,
                               f"{seg}: {i18n.tr('corte a mitad ({detail})', detail=detail)}")
                    return response
                try:
                    await response.write_eof()
                except Exception:
                    pass
                return response
        except web.HTTPException as exc:
            if exc.status == 403:
                reason = i18n.tr("destino no permitido")
            else:
                reason = getattr(exc, "reason", "") or f"HTTP {exc.status}"
            _live_diag(e, "segmento", False, f"{seg}: {reason}")
            raise
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            detail = str(exc).strip()
            why = f"{type(exc).__name__}: {detail[:100]}" if detail else type(exc).__name__
            _live_diag(e, "segmento", False, f"{seg}: {why}")
            raise web.HTTPBadGateway()

    def _remux_dir(key: str, session: str = "") -> Path:
        safe = re.sub(r"[^\w.-]+", "_", f"{key}-{session}" if session else key)
        return Path(config_mgr.data["paths"]["temp_dir"]) / ".live" / safe

    async def _start_remux(e: dict) -> dict:
        """Arranca (o reutiliza) el ffmpeg que convierte la captura en un HLS en claro."""
        rkey = _remux_key(e)
        key, session = rkey
        lock = remux_locks.setdefault(rkey, asyncio.Lock())
        async with lock:
            r = remuxes.get(rkey)
            if r and r.get("proc") is not None and r["proc"].returncode is None:
                r["last_seen"] = time.time()
                return r
            if r is not None:
                remuxes.pop(rkey, None)
                await _stop_remux_entry(r)
            # Cualquier remux anterior del mismo modelo pertenece a una sesión ya terminada.
            for other_key, other in list(remuxes.items()):
                if other_key[0] == key and other_key != rkey:
                    remuxes.pop(other_key, None)
                    await _stop_remux_entry(other)
            out = _remux_dir(key, session)
            await asyncio.to_thread(out.mkdir, parents=True, exist_ok=True)
            # Si el ffmpeg anterior murió, se continúa la numeración: reutilizar seg000000.ts
            # con otro contenido provoca errores de decodificación en el reproductor.
            def _segment_numbers() -> list[int]:
                return [int(m.group(1)) for p in out.iterdir()
                        if (m := re.fullmatch(r"seg(\d+)\.ts", p.name))]

            nums = await asyncio.to_thread(_segment_numbers)
            start = max(nums, default=-1) + 1
            with contextlib.suppress(FileNotFoundError):
                (out / "index.m3u8").unlink()
            ffmpeg_bin = wp._resolve_ffmpeg_bin(config_mgr)
            tail = [
                "-c", "copy", "-f", "hls",
                "-hls_time", "2", "-hls_list_size", "30",
                "-hls_flags", "delete_segments+omit_endlist+independent_segments+temp_file",
                "-hls_delete_threshold", "10",
                "-start_number", str(start),
                "-hls_segment_filename", str(out / "seg%06d.ts"),
                str(out / "index.m3u8"),
            ]
            log = open(out / "ffmpeg.log", "ab")
            r_new: dict | None = None
            try:
                if e.get("easy"):
                    sdir = session_mgr.session_dirs.get(key)
                    if not sdir or (session and Path(sdir).name != session):
                        raise web.HTTPNotFound()
                    video = Path(sdir) / "video"
                    r_new = {"proc": None, "dir": out, "last_seen": time.time(),
                             "feed": None, "log": log, "session": session, "key": key}

                    async def spawn_easy(part: int):
                        """ffmpeg para un tramo concreto; continúa la numeración de segmentos."""
                        segs_now = [int(m.group(1)) for p in out.iterdir()
                                    if (m := re.fullmatch(r"seg(\d+)\.ts", p.name))]
                        number = max(segs_now, default=-1) + 1
                        key_file = _easy_part_key_file(video, part)
                        key_hex = ((await asyncio.to_thread(key_file.read_text)).strip()
                                   if key_file is not None else "")
                        cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
                               *(["-decryption_key", key_hex] if key_hex else []),
                               "-f", "mp4", "-i", "pipe:0",
                               "-c", "copy", "-f", "hls",
                               "-hls_time", "2", "-hls_list_size", "30",
                               "-hls_flags", "delete_segments+omit_endlist+independent_segments+temp_file",
                               "-hls_delete_threshold", "10",
                               "-start_number", str(number),
                               "-hls_segment_filename", str(out / "seg%06d.ts"),
                               str(out / "index.m3u8")]
                        proc = await asyncio.create_subprocess_exec(
                            *cmd, stdin=asyncio.subprocess.PIPE,
                            stdout=asyncio.subprocess.DEVNULL, stderr=log)
                        r_new["proc"] = proc
                        return proc

                    r_new["proc"] = await spawn_easy(0)
                    r_new["feed"] = asyncio.create_task(_feed_easy(r_new["proc"], video, spawn_easy))
                else:
                    conn, url = e["connector"], e["url"]
                    playlists = await _fetch_validated_remux_playlist(conn, url)
                    if playlists is None:
                        _live_diag(e, "conversión", False,
                                   i18n.tr("la lista no es HLS válida o contiene un destino no permitido"))
                        raise web.HTTPServiceUnavailable()
                    headers = "".join(f"{k}: {v}\r\n" for k, v in conn.headers.items())
                    # La lista y sus medios (segmentos/claves/mapas) se sirven en loopback:
                    # el proxy valida cada salto de redirección en Python (W-02) y ffmpeg
                    # nunca habla con el host remoto ni puede seguir un 302 a una IP privada.
                    # W-05: cada remux usa su propio puerto y token aleatorio en la ruta
                    # (otro proceso local no puede leer la lista ni los medios); el
                    # contexto se guarda en la entrada y se cierra al terminar/cancelar
                    # el ffmpeg (también en el reap si el proceso muere antes).
                    playlist_cm = local_validated_playlist_url(
                        playlists,
                        validate=_safe_remote_url,
                        headers=dict(conn.headers),
                        proxy=proxy_url(config_mgr.data["settings"]) or None,
                    )
                    local_url = playlist_cm.__enter__()
                    try:
                        cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
                               "-protocol_whitelist", "http,https,tcp,tls,crypto",
                               "-max_redirects", "0",
                               "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
                               "-user_agent", conn.headers.get("User-Agent", ""),
                               "-headers", headers, *ffmpeg_proxy_args(config_mgr.data["settings"]),
                               "-i", local_url, *tail]
                        proc = await asyncio.create_subprocess_exec(
                            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=log,
                            env=loopback_bypass_proxy_env())
                    except BaseException:
                        playlist_cm.__exit__(*sys.exc_info())
                        raise
                    r_new = {"proc": proc, "dir": out, "last_seen": time.time(),
                             "feed": None, "log": log, "session": session, "key": key,
                             "playlist_cm": playlist_cm}
            except BaseException:
                with contextlib.suppress(Exception):
                    log.close()
                if r_new is not None:
                    await _stop_remux_entry(r_new)
                else:
                    await asyncio.to_thread(shutil.rmtree, out, ignore_errors=True)
                raise
            if r_new is None:
                raise web.HTTPInternalServerError()
            remuxes[rkey] = r_new
            asyncio.create_task(_reap_remux(rkey, r_new, remuxes, session_mgr))
            return r_new

    async def remux_playlist(request: web.Request) -> web.Response:
        tok = request.match_info["tok"]
        e = _get_live_proxy(tok)
        if not e:
            raise web.HTTPNotFound()
        r = await _start_remux(e)
        playlist = r["dir"] / "index.m3u8"
        for _ in range(60):
            if playlist.exists() and playlist.stat().st_size:
                _live_diag(e, "conversión", True)
                break
            proc = r.get("proc")
            if proc is None or proc.returncode is not None:
                rc = "?" if proc is None else proc.returncode
                _live_diag(e, "conversión", False,
                           i18n.tr("ffmpeg terminó con código {code} antes de crear la lista: {tail}",
                                   code=rc, tail=_remux_tail(r)))
                raise web.HTTPServiceUnavailable()
            await asyncio.sleep(0.25)
        else:
            _live_diag(e, "conversión", False,
                       i18n.tr("ffmpeg no creó la lista en 15 s: {tail}",
                               tail=_remux_tail(r)))
            raise web.HTTPServiceUnavailable()
        r["last_seen"] = time.time()
        text = await asyncio.to_thread(playlist.read_text, errors="ignore")
        return web.Response(text=text, content_type="application/vnd.apple.mpegurl",
                            headers={"Cache-Control": "no-store"})

    async def remux_file(request: web.Request) -> web.StreamResponse:
        tok = request.match_info["tok"]
        e = _get_live_proxy(tok)
        if not e:
            raise web.HTTPNotFound()
        r = remuxes.get(_remux_key(e))
        name = request.match_info["name"]
        if not r or not re.fullmatch(r"seg\d+\.ts", name):
            raise web.HTTPNotFound()
        path = r["dir"] / name
        if not path.exists():
            raise web.HTTPNotFound()
        r["last_seen"] = time.time()
        return web.FileResponse(path, headers={"Cache-Control": "no-store"})

    def _variant_payload(variants: list[dict]) -> list[dict]:
        """Lista de calidades para la app, sin URLs internas y sin repetir resolución."""
        out: list[dict] = []
        seen: set = set()
        for v in variants:  # ya vienen de mejor a peor
            height, bandwidth = v.get("height"), v.get("bandwidth")
            key = height if height else bandwidth
            if key in seen:
                continue
            seen.add(key)
            out.append({"height": height, "bandwidth": bandwidth})
        return out

    def _pick_variant(variants: list[dict], quality: str) -> dict | None:
        if not quality:
            return None
        for v in variants:
            if quality in (str(v.get("height") or ""), str(v.get("bandwidth") or "")):
                return v
        return None

    async def live(request: web.Request) -> web.Response:
        """Dirección en directo de una grabación en curso (por nombre de sesión), para el reproductor."""
        name = request.query.get("name", "")
        quality = request.query.get("quality", "").strip()
        for key, sdir in list(session_mgr.session_dirs.items()):
            if Path(sdir).name == name and key in session_mgr.live_urls:
                url, headers, connector = session_mgr.live_urls[key]
                h = {k.lower(): v for k, v in headers.items()}
                plat, _, user = key.partition("::")
                variants = getattr(connector, "media_variants", {}).get(name) or []
                # Si el grabador ya tiene una lista resuelta para esta sesión, se usa esa:
                # sigue viva y evita pedir otra a la API (rate limits, enlaces de un solo uso).
                cached = getattr(connector, "media_urls", {}).get(name)
                if cached and cached[0] and cached[0].startswith(("http://", "https://")):
                    video_url = cached[0]
                    chosen = _pick_variant(variants, quality)
                    if chosen:
                        video_url = chosen["url"]
                    # La lista que guardó el grabador puede haber caducado (reconexión, cambio
                    # de servidor...). Se comprueban vídeo y audio; si alguna ya no sirve, se
                    # pide un enlace nuevo.
                    if await _live_playlists_usable(
                        lambda u: _fetch_playlist(connector, u), video_url, cached[1],
                    ):
                        tok = secrets.token_urlsafe(12)
                        secret = getattr(connector, "media_secrets", {}).get(name)
                        _put_live_proxy(tok, {
                            "connector": connector, "url": video_url, "key": key,
                            "session": name, "mouflon_secret": secret,
                            "urls": {}, "audio": cached[1], "resolved": True,
                        })
                        return web.json_response({
                            "ok": True, "url": f"{request.url.origin()}/api/live/hls/{tok}.m3u8",
                            "user": user, "platform": plat, "user_agent": "", "referrer": "", "headers": [],
                            "variants": _variant_payload(variants), "quality": quality,
                        })
                    # La copia cacheada ya no sirve: no volver a reutilizarla en cada apertura.
                    getattr(connector, "media_urls", {}).pop(name, None)
                # Chaturbate da enlaces de un solo uso (el grabador ya gastó el suyo): se pide uno nuevo
                try:
                    fresh = await asyncio.wait_for(connector.get_stream_url(user), timeout=12)
                    if fresh:
                        url = fresh
                except Exception as exc:
                    print(i18n.tr("[i] Ver en directo: no se pudo pedir un enlace nuevo para {user} ({exc}); se usa el de la grabación",
                                  user=user, exc=exc))
                if not url:
                    return web.json_response({"ok": False, "msg": i18n.tr("No se pudo obtener el enlace del directo.")})
                # AmateurTV: el visor no puede descifrar la emisión (SAMPLE-AES/cbcs en fMP4),
                # así que el motor la convierte con ffmpeg en un HLS en claro.
                easy = url.startswith("easystream://")
                if easy or plat == "amateurtv":
                    tok = secrets.token_urlsafe(12)
                    _put_live_proxy(tok, {
                        "connector": connector, "url": url, "key": key,
                        "session": name, "easy": easy, "urls": {},
                    })
                    return web.json_response({
                        "ok": True, "url": f"{request.url.origin()}/api/live/remux/{tok}/index.m3u8",
                        "user": user, "platform": plat, "user_agent": "", "referrer": "", "headers": [],
                        "variants": [],
                    })
                # El motor sirve la lista y los segmentos: el navegador no puede mandar
                # cabeceras como Referer, y algunas plataformas las exigen.
                tok = secrets.token_urlsafe(12)
                _put_live_proxy(tok, {
                    "connector": connector, "url": url, "key": key,
                    "session": name, "urls": {}, "audio": None, "resolved": False,
                })
                url = f"{request.url.origin()}/api/live/hls/{tok}.m3u8"
                return web.json_response({
                    "ok": True, "url": url, "user": user, "platform": plat,
                    "user_agent": h.get("user-agent", ""), "referrer": h.get("referer", ""),
                    "headers": [f"{k}: {v}" for k, v in headers.items() if k.lower() not in ("user-agent", "referer")],
                    "variants": _variant_payload(variants), "quality": quality,
                })
        return web.json_response({"ok": False, "msg": i18n.tr("Esa grabación ya no está en directo.")})

    # ------------------------------------------------------------------ perfil público de la modelo
    def _split_model(request: web.Request) -> tuple[str, str]:
        key = request.query.get("model", "")
        plat, _, user = key.partition("::")
        # el usuario con sus mayúsculas (Stripchat las distingue) si la app lo manda
        u = request.query.get("user", "")
        return plat.lower(), (u if u and u.lower() == user.lower() else user)

    async def get_profile(request: web.Request) -> web.Response:
        import main as _main
        plat, user = _split_model(request)
        config_mgr.reload()
        res = await profiles.get_profile(_main.RUNTIME.get("connectors") or {}, plat, user,
                                         refresh=request.query.get("refresh") == "1")
        return web.json_response(res)

    async def get_posts_summary(request: web.Request) -> web.Response:
        plat, user = _split_model(request)
        await asyncio.to_thread(config_mgr.reload)
        output_dir = Path(config_mgr.data.get("paths", {}).get("output_dir") or ".")
        key = posts.demo_state_key(plat, user)
        state = await asyncio.to_thread(posts.PostsState)
        summary = await asyncio.to_thread(posts.model_posts_summary, state, key, output_dir)
        return web.json_response({"ok": True, "key": key, **summary})

    def _valid_avatar_platform(plat: str) -> str:
        plat = profiles.PLATFORM_ALIASES.get(plat, plat)
        return plat if plat in profiles.PLATFORM_LABELS else ""

    async def get_avatar(request: web.Request) -> web.StreamResponse:
        plat, user = _split_model(request)
        plat = _valid_avatar_platform(plat)
        if not plat or not profiles.VALID_USER.match(user or ""):
            raise web.HTTPNotFound()
        f = await asyncio.to_thread(profiles.avatar_file, plat, user)
        if not f:
            raise web.HTTPNotFound()
        # no-cache: el navegador revalida (304 si no cambió) y ve al momento una foto
        # sustituida; con max-age largo la lista seguía mostrando la imagen genérica.
        mime = await asyncio.to_thread(profiles.image_mime, f)
        return web.FileResponse(f, headers={"Cache-Control": "no-cache", "Content-Type": mime})

    async def get_profile_media(request: web.Request) -> web.StreamResponse:
        plat, user = _split_model(request)
        video = request.query.get("video") == "1"
        mid = request.query.get("id", "")
        f = await asyncio.to_thread(lambda: profiles.profile_media_file(plat, user, mid, video=video))
        if not f:
            raise web.HTTPNotFound()
        mime = await asyncio.to_thread(profiles.media_mime, f)
        return web.FileResponse(f, headers={"Cache-Control": "max-age=86400",
                                           "Content-Type": mime})

    async def get_avatars(request: web.Request) -> web.Response:
        keys = await asyncio.to_thread(profiles.avatar_keys)
        return web.json_response({"keys": keys})

    async def ping(request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "app": "StreamRecorder", "time": time.time()})

    async def lang(request: web.Request) -> web.Response:
        """Idioma general del motor: la app lo fija al arrancar y al cambiarlo en Ajustes."""
        if request.method == "POST":
            code = i18n.set_language((await body(request)).get("lang"))
            try:
                session_mgr.state.set_language(code)
            except Exception:
                pass
        else:
            code = i18n.get_language()
        return web.json_response({"ok": True, "lang": code})

    # ------------------------------------------------------------------ actualizaciones
    # El actualizador de la app pide el manifiesto al motor: según el canal configurado
    # (Ajustes → General) devuelve el último release estable o la última beta publicada.
    UPDATE_REPO = "StreamRecorderApp/StreamRecorder"
    UPDATE_STABLE = f"https://github.com/{UPDATE_REPO}/releases/latest/download/latest.json"
    UPDATE_RELEASES = f"https://api.github.com/repos/{UPDATE_REPO}/releases?per_page=30"

    async def _fetch_json(session: aiohttp.ClientSession, url: str):
        async with session.get(url, headers={"Accept": "application/json", "User-Agent": "StreamRecorder"}) as resp:
            if resp.status != 200:
                return None
            return await resp.json(content_type=None)

    async def update_manifest(request: web.Request) -> web.Response:
        config_mgr.reload()
        channel = str(config_mgr.data["settings"].get("update_channel", "stable")).lower()
        async with aiohttp.ClientSession(proxy=proxy_url(config_mgr.data["settings"]) or None) as session:
            manifest = None
            if channel == "beta":
                # Las betas son pre-lanzamientos: se coge la más nueva con su latest.json
                releases = await _fetch_json(session, UPDATE_RELEASES) or []
                for rel in releases:
                    if not isinstance(rel, dict) or rel.get("draft") or not rel.get("prerelease"):
                        continue
                    for asset in rel.get("assets") or []:
                        if asset.get("name") == "latest.json" and asset.get("browser_download_url"):
                            manifest = await _fetch_json(session, asset["browser_download_url"])
                            break
                    if manifest is not None:
                        break
            else:
                manifest = await _fetch_json(session, UPDATE_STABLE)
        if not isinstance(manifest, dict):
            raise web.HTTPNotFound()
        return web.json_response(manifest)

    app.router.add_get("/api/ping", ping)
    app.router.add_get("/api/lang", lang)
    app.router.add_post("/api/lang", lang)
    app.router.add_get("/api/updates/latest.json", update_manifest)
    app.router.add_get("/api/profile", get_profile)
    app.router.add_get("/api/posts/summary", get_posts_summary)
    app.router.add_get("/api/profile/avatar", get_avatar)
    app.router.add_get("/api/profile/media", get_profile_media)
    app.router.add_get("/api/profile/avatars", get_avatars)
    app.router.add_get("/api/live", live)
    app.router.add_get("/api/live/hls/{tok}.m3u8", live_hls)
    app.router.add_get("/api/live/hls/{tok}/video.m3u8", live_video)
    app.router.add_get("/api/live/hls/{tok}/audio.m3u8", live_audio)
    app.router.add_get("/api/live/seg/{tok}/{name}", live_seg)
    app.router.add_get("/api/live/remux/{tok}/index.m3u8", remux_playlist)
    app.router.add_get("/api/live/remux/{tok}/{name}", remux_file)
    app.router.add_get("/api/state", get_state)
    app.router.add_get("/api/events", events)
    app.router.add_get("/api/log", get_log)
    app.router.add_get("/api/diagnostics", diagnostics)
    app.router.add_post("/api/diagnostics", diagnostics)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_post("/api/settings", post_settings)
    app.router.add_post("/api/recording", recording)
    app.router.add_get("/login", login)
    app.router.add_post("/login", login)
    app.router.add_post("/api/model", model_action)
    app.router.add_post("/api/models/add", model_add)
    app.router.add_get("/api/models/export", models_export)
    app.router.add_post("/api/models/import", models_import)
    app.router.add_post("/api/recover-temp", recover_temp)
    app.router.add_post("/api/notify/test", notify_test)
    app.router.add_post("/api/shutdown", shutdown)
    app.router.add_post("/api/record-url", record_url)
    # Las peticiones OPTIONS (preflight CORS) las responde origin_guard directamente.
