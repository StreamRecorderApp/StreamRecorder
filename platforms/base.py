from abc import ABC, abstractmethod
import asyncio
import base64
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass
import os
from contextvars import ContextVar
import hashlib
from pathlib import Path
import queue
import re
import struct
import threading
import time
import weakref
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse
import zlib

import aiohttp

try:
    # Cliente con la huella TLS/HTTP2 de Chrome. Algunos CDN (Chaturbate) responden
    # «403 w3: Forbidden» a cualquier cliente "de script", aunque las cabeceras sean las mismas.
    from curl_cffi.requests import AsyncSession as BrowserSession
    from curl_cffi.requests import Session as SyncBrowserSession
except ImportError:  # sin el paquete se sigue usando aiohttp (con los CDN que no filtran)
    BrowserSession = None
    SyncBrowserSession = None

from core import i18n
from core.fmp4_fix import init_resolution
from core.url_safety import (
    hls_embedded_urls, hls_playlist_urls_allowed, redact_url, response_final_url,
    safe_aiohttp_get, safe_browser_get, safe_remote_url, url_literal_allowed,
)

# Claves conocidas de Mouflon (extraídas de bundle de producción de Stripchat)
KNOWN_MOUFLON_KEYS: dict[str, str] = {
    "NTK9aqcLmNFMWrpQ": "tOcYOap4Ty1l9Jzb",
    "test": "secret",
}

EXPIRED_PLAYLIST_STATUSES = frozenset({401, 403, 404, 410, 424})


class _DaemonExecutor:
    """Hilos daemon para sacar las descargas de medios del bucle de asyncio.

    curl_cffi y el descifrado TLS de aiohttp corrían en el hilo del bucle: con muchas
    grabaciones a la vez lo bloqueaban varios segundos y todas las listas HLS se quedaban
    atrás (huecos de continuidad masivos en casi todas las sesiones). Con la red en hilos
    propios el bucle sigue atendiendo listas, temporizadores y la API aunque haya
    descargas pesadas, y al cerrar la app no espera a peticiones colgadas.
    """

    def __init__(self, workers: int, name: str) -> None:
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        for i in range(workers):
            threading.Thread(target=self._worker, name=f"{name}-{i}", daemon=True).start()

    def submit(self, fn, /, *args, **kwargs) -> Future:
        fut: Future = Future()
        self._q.put((fut, fn, args, kwargs))
        return fut

    def _worker(self) -> None:
        while True:
            fut, fn, args, kwargs = self._q.get()
            if not fut.set_running_or_notify_cancel():
                continue
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:
                fut.set_exception(exc)
            else:
                fut.set_result(result)


# Las listas van en un pool aparte: así una descarga de segmento lenta o atascada no
# retrasa el refresco de la lista de ninguna emisión.
MEDIA_PLAYLIST_WORKERS = 24
MEDIA_SEGMENT_WORKERS = 32
MEDIA_VIEWER_SEGMENT_WORKERS = 8
MEDIA_REQUEST_GRACE = 0.5  # margen sobre el timeout de curl para esperas en cola
MAX_PLAYLIST_BYTES = 1 << 20
MAX_SEGMENT_BYTES = 64 * 1024 * 1024
MAX_GAP_STATES = 500
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_MEDIA_PLAYLIST_POOL = _DaemonExecutor(MEDIA_PLAYLIST_WORKERS, "media-playlist")
_MEDIA_SEGMENT_POOL = _DaemonExecutor(MEDIA_SEGMENT_WORKERS, "media-segment")
# Los segmentos del visor no deben quitar hilos de descarga a las grabaciones.
_MEDIA_VIEWER_SEGMENT_POOL = _DaemonExecutor(MEDIA_VIEWER_SEGMENT_WORKERS, "media-viewer-seg")
_THREAD_MEDIA_SESSION = threading.local()


class MediaFetchResult(tuple):
    """(status, content_type, body) con la URL final efectiva tras redirecciones."""

    final_url: str

    def __new__(cls, status, content_type, body, final_url: str):
        obj = super().__new__(cls, (status, content_type, body))
        obj.final_url = str(final_url)
        return obj


def _url_path_lower(url: str) -> str:
    try:
        return urlparse(url).path.lower()
    except ValueError:
        return url.split("?", 1)[0].lower()


def _is_fmp4_url(url: str, has_map: bool = False) -> bool:
    if has_map:
        return True
    path = _url_path_lower(url)
    return ".mp4" in path or ".m4s" in path or "fmp4" in path


def _init_extension(url: str) -> str:
    path = _url_path_lower(url)
    if ".ts" in path and not any(x in path for x in (".mp4", ".m4s", "fmp4")):
        return ".ts"
    return ".mp4"


def _is_media_playlist(url: str) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith((".m3u8", ".m3u")) or "playlist" in path


def _sync_media_session(proxy: str, dns: tuple[str, ...]):
    """Sesión síncrona de curl_cffi propia de cada hilo (una conexión reutilizable)."""
    key = (SyncBrowserSession, proxy, dns)
    state = getattr(_THREAD_MEDIA_SESSION, "value", None)
    if state is not None and state[0] == key:
        return state[1]
    if state is not None:
        try:
            state[1].close()
        except Exception:
            pass
    options: dict = {"impersonate": "chrome"}
    if proxy:
        options["proxy"] = proxy
    if dns:
        options["dns"] = list(dns)
    session = SyncBrowserSession(**options)
    _THREAD_MEDIA_SESSION.value = (key, session)
    return session


def _sync_media_fetch(url: str, headers: dict, timeout: float, proxy: str,
                      dns: tuple[str, ...], max_bytes: int | None = None
                      ) -> tuple[int, str, bytes, str]:
    session = _sync_media_session(proxy, dns)
    resp = session.get(url, headers=headers, timeout=timeout,
                       allow_redirects=False, stream=True)
    try:
        status = int(resp.status_code)
        ctype = str(resp.headers.get("content-type") or "")
        location = str(resp.headers.get("location") or "")
        if status in REDIRECT_STATUSES:
            return status, ctype, b"", location
        if hasattr(resp, "iter_content"):
            out = bytearray()
            for chunk in resp.iter_content():
                if not chunk:
                    continue
                out.extend(chunk)
                if max_bytes is not None and len(out) > max_bytes:
                    raise ValueError(f"respuesta demasiado grande (> {max_bytes} bytes)")
            return status, ctype, bytes(out), ""
        body = bytes(getattr(resp, "content", b""))
        if max_bytes is not None and len(body) > max_bytes:
            raise ValueError(f"respuesta demasiado grande (> {max_bytes} bytes)")
        return status, ctype, body, ""
    finally:
        try:
            resp.close()
        except Exception:
            pass


async def _await_media_future(fut: Future, timeout: float):
    """Espera un Future de hilo con límite total (incluye el tiempo en cola)."""
    loop = asyncio.get_running_loop()
    waiter = loop.create_future()

    def _deliver(_done) -> None:
        def _set() -> None:
            if waiter.done():
                return
            if fut.cancelled():
                waiter.cancel()
                return
            exc = fut.exception()
            if exc is not None:
                waiter.set_exception(exc)
            else:
                waiter.set_result(fut.result())
        try:
            loop.call_soon_threadsafe(_set)
        except RuntimeError:
            pass

    fut.add_done_callback(_deliver)
    deadline = max(0.05, float(timeout) + max(0.0, MEDIA_REQUEST_GRACE))
    try:
        return await asyncio.wait_for(waiter, timeout=deadline)
    except asyncio.CancelledError:
        fut.cancel()
        raise
    except asyncio.TimeoutError:
        fut.cancel()
        raise


def _ts_validation_error(data: bytes) -> str | None:
    """None si `data` parece un MPEG-TS completo; si no, el motivo.

    Se comprueba que todos los paquetes midan 188 bytes y empiecen por 0x47: así un
    fragmento cortado a mitad de descarga no se guarda como si estuviera entero.
    """
    if len(data) < 188:
        return "fragmento MPEG-TS demasiado corto"
    for start in range(min(188, len(data))):
        if data[start] != 0x47:
            continue
        remaining = len(data) - start
        if remaining < 188 or remaining % 188:
            continue
        if all(data[start + off] == 0x47 for off in range(0, remaining, 188)):
            return None
    return "no parece un fragmento MPEG-TS válido o está incompleto"


def _mp4_validation_error(data: bytes) -> str | None:
    """None si las cajas fMP4 de nivel superior están completas; si no, el motivo.

    Un fMP4 siempre se compone de cajas con tamaño declarado. Si una caja se pasa del
    final (o sobran bytes), el fragmento llegó truncado y no debe entrar en el montaje.
    """
    size_total = len(data)
    if size_total < 8:
        return "fragmento fMP4 demasiado corto"
    off = 0
    seen: set[bytes] = set()
    while off + 8 <= size_total:
        size, typ = struct.unpack_from(">I4s", data, off)
        header = 8
        if size == 1:
            if off + 16 > size_total:
                return "fragmento fMP4 truncado en la cabecera de una caja"
            size = struct.unpack_from(">Q", data, off + 8)[0]
            header = 16
        elif size == 0:
            size = size_total - off
        if size < header or off + size > size_total:
            name = typ.decode("latin-1", "replace")
            return f"fragmento fMP4 truncado (caja {name})"
        seen.add(typ)
        off += size
    if off != size_total:
        return "fragmento fMP4 truncado (bytes sueltos al final)"
    known = {b"ftyp", b"styp", b"moov", b"moof", b"sidx", b"mdat", b"free", b"skip", b"prft", b"emsg"}
    if not seen & known:
        return "no parece un fragmento fMP4 válido"
    return None

# Calidad propia de una modelo durante una llamada (no se mezcla entre tareas).
_QUALITY_OVERRIDE: ContextVar[str | None] = ContextVar("sr_quality_override", default=None)


@contextmanager
def quality_override(quality: str | None):
    """Fija la calidad de grabación solo durante esta llamada (y las tareas que cree)."""
    text = str(quality or "").strip().lower()
    token = _QUALITY_OVERRIDE.set(text or None)
    try:
        yield
    finally:
        _QUALITY_OVERRIDE.reset(token)


def recording_quality(settings: dict) -> str:
    """Calidad efectiva: la de la modelo si la tiene, si no la global."""
    return _QUALITY_OVERRIDE.get() or str((settings or {}).get("recording_quality", "best"))


class _HostThrottle:
    """Espaciado mínimo entre peticiones a un mismo host (compartido por toda la app).

    Las consultas de vigilancia (prioridad alta) pasan antes que las tareas de fondo
    (fotos, perfiles, posts). Una petición de fondo que lleva mucho esperando recibe un
    turno igualmente para que ninguna tarea quede parada del todo. También guarda un
    enfriamiento compartido cuando la plataforma responde 429.
    """

    _state: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
    FAIR_WAIT = 30.0

    @classmethod
    def _host_state(cls, host: str) -> tuple[asyncio.AbstractEventLoop, dict]:
        loop = asyncio.get_running_loop()
        hosts = cls._state.get(loop)
        if hosts is None:
            hosts = {}
            cls._state[loop] = hosts
        state = hosts.get(host)
        if state is None:
            state = {"waiters": [], "last": 0.0, "seq": 0, "blocked_until": 0.0}
            hosts[host] = state
        return loop, state

    @classmethod
    def cooldown_remaining(cls, host: str) -> float:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return 0.0
        hosts = cls._state.get(loop)
        state = hosts.get(host) if hosts else None
        if not state:
            return 0.0
        return max(0.0, float(state.get("blocked_until", 0.0)) - loop.time())

    @classmethod
    def set_cooldown(cls, host: str, seconds: float) -> None:
        loop, state = cls._host_state(host)
        until = loop.time() + max(0.0, float(seconds))
        state["blocked_until"] = max(float(state.get("blocked_until", 0.0)), until)

    @classmethod
    async def wait(cls, host: str, min_interval: float, priority: int = 0) -> None:
        if min_interval <= 0:
            return
        loop, state = cls._host_state(host)
        state["seq"] += 1
        entry = (int(priority), state["seq"], loop.time())
        state["waiters"].append(entry)
        try:
            while True:
                now = loop.time()
                blocked = float(state.get("blocked_until", 0.0))
                if blocked > now:
                    await asyncio.sleep(min(0.2, max(0.01, blocked - now)))
                    continue
                waiters = state["waiters"]
                overdue = [w for w in waiters if now - w[2] >= cls.FAIR_WAIT]
                if overdue:
                    # Entre peticiones ya pasadas de FAIR_WAIT manda el orden de llegada
                    # (no la prioridad): en relojes de poca resolución dos entradas pueden
                    # compartir marca de tiempo y la de fondo no debe quedar detrás.
                    best = min(overdue, key=lambda w: (w[2], w[1]))
                else:
                    best = min(waiters, key=lambda w: (-w[0], w[1]))
                if best == entry:
                    delay = state["last"] + min_interval - now
                    if delay <= 0:
                        state["last"] = now
                        waiters.remove(entry)
                        return
                    # Dormir en tramos cortos: si llega una petición de más prioridad
                    # o pasa el tiempo de justicia, se recalcula sin quedarse colgado.
                    await asyncio.sleep(max(0.01, min(delay, 0.1)))
                else:
                    if entry[0] < best[0]:
                        # Las de fondo despiertan al cumplir FAIR_WAIT para poder pasar.
                        until_fair = entry[2] + cls.FAIR_WAIT - now
                        pause = min(0.1, max(0.01, until_fair))
                    else:
                        pause = 0.1
                    await asyncio.sleep(pause)
        finally:
            try:
                state["waiters"].remove(entry)
            except ValueError:
                pass


class RateLimited(Exception):
    """La plataforma bloquea por exceso de peticiones; incluye el tiempo de espera."""

    def __init__(self, message: str = "", retry_after: float = 90.0):
        super().__init__(message)
        self.retry_after = float(retry_after)


class TransientPlatformError(Exception):
    """Fallo pasajero al comprobar una sala (5xx, WAF, red, respuesta inválida).

    No significa que la modelo esté desconectada: no debe hacer crecer el backoff de
    offline ni borrar el último estado conocido.
    """


@dataclass
class PlaylistResolution:
    """Resultado de resolver una lista maestra, propio de cada llamada (sin estado compartido)."""
    video_url: str
    audio_url: str | None
    variants: list[dict]
    ok: bool
    expired: bool = False
    mouflon_secret: str | None = None
    http_status: int = 0

    def __iter__(self):
        # Compatibilidad con `url, audio = await _resolve_playlists(...)`.
        yield self.video_url
        yield self.audio_url


class BasePlatform(ABC):
    name: str = "Base"
    api_host: str = ""
    api_min_interval: float = 0.0  # segundos mínimos entre consultas a la API de la plataforma
    # ¿Las listas y segmentos solo se pueden pedir con la huella TLS de un navegador?
    media_needs_browser_tls: bool = False
    # Stripchat puede devolver una lista maestra reducida al inicio y añadir la fuente
    # después (o variar entre edges). Si está activo, se refresca el master y, si aparece
    # una calidad mejor, se reinicia la captura; la ventana solo acelera los refrescos.
    refresh_master_variants: bool = False
    master_refresh_first_delay: float = 3.0
    master_refresh_fast_interval: float = 10.0
    master_refresh_slow_interval: float = 120.0
    master_upgrade_window: float = 25.0

    def __init__(self, session: aiohttp.ClientSession, settings: dict):
        self.session = session
        self.settings = settings
        self._browser_session = None
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "*/*",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        }
        self._mouflon_secret: str | None = None
        # nombre de sesión -> (playlist de vídeo, playlist de audio) ya resueltas y en uso
        self.media_urls: dict[str, tuple[str, str | None]] = {}
        # nombre de sesión -> variantes de calidad de la lista maestra (mejor primero)
        self.media_variants: dict[str, list[dict]] = {}
        self.last_master_variants: list[dict] = []
        # usuario (minúsculas) -> motivo por el que no se puede grabar aunque esté en directo
        self.unrecordable: dict[str, str] = {}
        # Espectadores actuales por usuario (cuando la plataforma los publica)
        self.viewer_counts: dict[str, int] = {}
        # usuario -> marca monotónica de la última actualización aceptada (throttle)
        self._viewers_refreshed_at: dict[str, float] = {}
        # la última resolución de lista maestra salió bien (para no reintentar un enlace muerto)
        self.last_resolve_ok: bool = True
        self.record_outcomes: dict[str, str] = {}
        self.media_secrets: dict[str, str] = {}
        # master_url -> (marca monotónica, resolución) para que la sesión nueva herede la
        # variante superior recién descubierta sin volver a depender del edge anterior.
        self.master_upgrade_hints: dict[str, tuple[float, PlaylistResolution]] = {}
        # Espaciado adaptativo ante 429: se alarga al recibir bloqueos y se relaja poco a
        # poco cuando la API vuelve a responder. Es por conector (un host de plataforma).
        self._api_slowdown = 1.0
        self._api_ok_streak = 0

    def _viewers_refresh_seconds(self) -> float:
        """Cada cuánto se acepta una nueva cifra de espectadores.

        Es independiente de check_interval_seconds: el motor sigue comprobando los canales a
        su ritmo, pero viewer_counts no se refresca más de una vez cada N segundos.
        0 = actualizar en cada ciclo. Si el conector no trae la clave (tests aislados), no se
        limita, para conservar el comportamiento de siempre.
        """
        settings = getattr(self, "settings", None)
        if not isinstance(settings, dict) or "viewers_refresh_seconds" not in settings:
            return 0.0
        try:
            return max(0.0, float(settings.get("viewers_refresh_seconds") or 0))
        except (TypeError, ValueError):
            return 0.0

    def _forget_viewers(self, username: str) -> None:
        key = str(username or "").strip().lower()
        if not key:
            return
        self.viewer_counts.pop(key, None)
        refreshed = getattr(self, "_viewers_refreshed_at", None)
        if isinstance(refreshed, dict):
            refreshed.pop(key, None)

    def _remember_viewers(self, username: str, data: object) -> None:
        """Guarda los espectadores si la respuesta de la plataforma los incluye.

        Respeta `viewers_refresh_seconds`: guardar 0 o limpiar el dato no se limita, para no
        dejar un número viejo cuando la sala deja de estar pública.
        """
        key = str(username or "").strip().lower()
        if not key:
            return
        refreshed = getattr(self, "_viewers_refreshed_at", None)
        if not isinstance(refreshed, dict):
            refreshed = {}
            self._viewers_refreshed_at = refreshed
        if not isinstance(data, dict):
            self.viewer_counts.pop(key, None)
            refreshed.pop(key, None)
            return
        count: int | None = None
        for field in ("num_viewers", "viewers", "viewersCount", "viewerCount", "viewer_count"):
            value = data.get(field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                count = max(0, int(value))
                break
            if isinstance(value, dict):
                for nested in ("totalNumber", "total", "count"):
                    num = value.get(nested)
                    if isinstance(num, (int, float)) and not isinstance(num, bool):
                        count = max(0, int(num))
                        break
            if count is not None:
                break
        if count is None:
            self.viewer_counts.pop(key, None)
            refreshed.pop(key, None)
            return
        interval = self._viewers_refresh_seconds()
        now = time.monotonic()
        last = refreshed.get(key)
        if (interval > 0 and count > 0 and key in self.viewer_counts
                and last is not None and now - last < interval):
            return
        self.viewer_counts[key] = count
        refreshed[key] = now

    def _api_effective_interval(self) -> float:
        """Espaciado actual: el base multiplicado por la penalización adaptativa por 429."""
        base = float(self.api_min_interval or 0.0)
        if base <= 0:
            return 0.0
        scale = float(getattr(self, "_api_slowdown", 1.0) or 1.0)
        return base * max(1.0, scale)

    def _api_note_rate_limited(self) -> None:
        """Un 429 real alarga el espaciado (hasta 3x) para no volver a chocar enseguida."""
        if float(self.api_min_interval or 0.0) <= 0:
            return
        scale = float(getattr(self, "_api_slowdown", 1.0) or 1.0)
        self._api_slowdown = min(3.0, scale * 1.5)
        self._api_ok_streak = 0

    def _api_note_ok(self) -> None:
        """Tras 25 respuestas seguidas sin 429 relaja un poco el espaciado."""
        scale = float(getattr(self, "_api_slowdown", 1.0) or 1.0)
        if scale <= 1.0:
            self._api_ok_streak = 0
            return
        streak = int(getattr(self, "_api_ok_streak", 0) or 0) + 1
        if streak >= 25:
            self._api_slowdown = max(1.0, scale - 0.25)
            streak = 0
        self._api_ok_streak = streak

    async def _api_get_json(self, url: str, headers: dict | None = None, retries: int = 3,
                            priority: int = 0):
        """GET de una API con espaciado por host y enfriamiento compartido ante 429.

        Devuelve (status, json|None). Lanza RateLimited si la plataforma bloquea por
        exceso de peticiones o si la respuesta llega corrupta; el enfriamiento es
        compartido por todos los que usan el mismo host (sondeo, posts, perfiles, visor).
        """
        host = urlparse(url).netloc
        remaining = _HostThrottle.cooldown_remaining(host)
        if remaining > 0:
            raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                      platform=self.name), retry_after=remaining)
        interval = self._api_effective_interval()
        if interval > 0:
            await _HostThrottle.wait(host, interval, priority)
        remaining = _HostThrottle.cooldown_remaining(host)
        if remaining > 0:
            raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                      platform=self.name), retry_after=remaining)
        try:
            async with safe_aiohttp_get(
                self.session, url, validate=safe_remote_url,
                headers=headers or self.headers, timeout=15,
            ) as resp:
                if resp.status == 429:
                    headers_obj = getattr(resp, "headers", None) or {}
                    retry_after = 90.0
                    try:
                        raw = headers_obj.get("Retry-After") or headers_obj.get("retry-after")
                        if raw is not None:
                            retry_after = max(5.0, min(600.0, float(raw)))
                    except (TypeError, ValueError):
                        pass
                    self._api_note_rate_limited()
                    _HostThrottle.set_cooldown(host, retry_after)
                    raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                              platform=self.name), retry_after=retry_after)
                self._api_note_ok()
                if resp.status != 200:
                    # El cuerpo del error suele traer el motivo («sala baneada»...)
                    try:
                        return resp.status, await resp.json(content_type=None)
                    except zlib.error:
                        raise
                    except Exception:
                        return resp.status, None
                try:
                    return 200, await resp.json(content_type=None)
                except zlib.error:
                    raise
                except Exception:
                    return 200, None
        except RateLimited:
            raise
        except zlib.error as exc:
            # Respuesta con la codificación mal puesta: se trata como bloqueo y se descansa
            raise RateLimited(i18n.tr("{platform} devolvió una respuesta ilegible ({exc})",
                                      platform=self.name, exc=exc)) from exc

    def _browser(self, required: bool = False):
        """Sesión con huella de Chrome, creada solo si la plataforma la necesita.

        Chaturbate responde `403 w3: Forbidden` a aiohttp, requests, curl y ffmpeg, y `200`
        al mismo enlace pedido con la huella TLS/HTTP2 de un navegador. Se reutiliza una sola
        sesión por conector y se aplica el proxy configurado, igual que la de aiohttp.

        `max_clients` es cuántas peticiones caben a la vez: con el valor por defecto (10) y
        muchas grabaciones simultáneas, las peticiones hacían cola hasta agotar su tiempo de
        espera y el registro mostraba «Error HTTP 0». Se deja holgado para el número normal
        de canales grabando a la vez.
        """
        if not (self.media_needs_browser_tls or required) or BrowserSession is None:
            return None
        if self._browser_session is None:
            options = {"impersonate": "chrome", "timeout": 25, "max_clients": 64}
            proxy = str(self.settings.get("proxy_url") or "").strip()
            if proxy:
                options["proxy"] = proxy
            # DNS propio para el cliente de navegador (vacío = los del sistema). Sirve cuando
            # el DNS del sistema tarda o se cae: libcurl espera 15 s y la petición falla.
            dns = str(self.settings.get("dns_servers") or "").replace(",", " ").split()
            if dns:
                options["dns"] = dns
            self._browser_session = BrowserSession(**options)
        return self._browser_session

    async def _browser_fetch(self, url: str, headers: dict | None = None, timeout: int = 20):
        """GET con huella TLS de navegador. Devuelve (status, content_type, bytes) o None.

        Sirve de reintento cuando Cloudflare responde 403 a un cliente de script (aiohttp),
        aunque la plataforma no use normalmente la huella de navegador para sus medios.
        """
        browser = self._browser(required=True)
        if browser is None:
            return None
        try:
            resp = await safe_browser_get(
                browser, url, validate=safe_remote_url,
                headers=headers or self.headers, timeout=timeout,
            )
            return MediaFetchResult(
                int(resp.status_code),
                str(resp.headers.get("content-type") or ""),
                bytes(resp.content),
                response_final_url(resp, url),
            )
        except Exception:
            return None

    def _media_network(self) -> tuple[str, tuple[str, ...]]:
        settings = getattr(self, "settings", None) or {}
        proxy = str(settings.get("proxy_url") or "").strip()
        dns = tuple(str(settings.get("dns_servers") or "").replace(",", " ").split())
        return proxy, dns

    async def _media_fetch_async(self, url: str, headers: dict, timeout: float):
        """Respaldo con aiohttp si no está instalado curl_cffi (para pruebas o entornos mínimos).

        Valida la URL y cada salto de redirección en ambos clientes (navegador y aiohttp).
        """
        browser = self._browser()
        if browser is not None:
            try:
                resp = await safe_browser_get(
                    browser, url, validate=safe_remote_url, headers=headers, timeout=timeout
                )
            except Exception as exc:
                self._warn_media_error(exc)
                return 0, "", b""
            content_type = str(resp.headers.get("content-type") or "")
            return MediaFetchResult(
                resp.status_code, content_type, bytes(resp.content),
                response_final_url(resp, url),
            )
        try:
            async with safe_aiohttp_get(
                self.session, url, validate=safe_remote_url, headers=headers, timeout=timeout
            ) as resp:
                return MediaFetchResult(
                    resp.status, str(resp.content_type or ""), await resp.read(),
                    response_final_url(resp, url),
                )
        except Exception as exc:
            self._warn_media_error(exc)
            return 0, "", b""

    async def _media_fetch(self, url: str, headers: dict | None = None, timeout: int = 20,
                           lane: str = "recording"):
        """GET de una lista o un segmento. Devuelve (status, content_type, bytes).

        La petición se hace en un hilo con una sesión síncrona de curl_cffi (huella TLS de
        navegador), nunca en el bucle de asyncio: así una descarga pesada o un TLS lento no
        bloquea el refresco de las listas HLS del resto de grabaciones. El timeout cubre
        también la espera en cola. Los errores de red se devuelven como status 0.

        Cada salto de redirección se pide sin seguirla y se valida con `safe_remote_url`.
        Límite conocida: `safe_remote_url` resuelve DNS antes de que curl_cffi conecte; no
        se fija la IP en el socket (pinning DNS/TOCTOU pendiente).
        """
        headers = dict(headers or self.headers)
        if not await safe_remote_url(url):
            self._warn_media_error(ValueError("destino no permitido"))
            return 0, "", b""
        if SyncBrowserSession is None:
            return await self._media_fetch_async(url, headers, timeout)
        proxy, dns = self._media_network()
        is_playlist = _is_media_playlist(url)
        if is_playlist:
            pool = _MEDIA_PLAYLIST_POOL
        elif lane == "viewer":
            pool = _MEDIA_VIEWER_SEGMENT_POOL
        else:
            pool = _MEDIA_SEGMENT_POOL
        max_bytes = MAX_PLAYLIST_BYTES if is_playlist else MAX_SEGMENT_BYTES
        current_url = url
        for hop in range(6):
            fut = pool.submit(_sync_media_fetch, current_url, headers, timeout, proxy, dns, max_bytes)
            try:
                status, ctype, body, location = await _await_media_future(fut, timeout)
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError:
                self._warn_media_error(TimeoutError("media request timed out waiting for a worker"))
                return 0, "", b""
            except Exception as exc:
                self._warn_media_error(exc)
                return 0, "", b""
            if status in REDIRECT_STATUSES and location:
                next_url = urljoin(current_url, location)
                if not await safe_remote_url(next_url):
                    self._warn_media_error(ValueError("destino no permitido tras redirección"))
                    return 0, "", b""
                current_url = next_url
                continue
            return MediaFetchResult(status, ctype, body, current_url)
        self._warn_media_error(ValueError("demasiadas redirecciones"))
        return 0, "", b""

    def _warn_media_error(self, exc: Exception) -> None:
        """Explica un «HTTP 0» una vez cada minuto por plataforma (antes se perdía el motivo)."""
        now = time.time()
        if now - getattr(self, "_last_media_warn", 0.0) < 60:
            return
        self._last_media_warn = now
        print(i18n.tr("[!] {name}: error de red al pedir medios ({kind}: {detail})",
                      name=self.name, kind=type(exc).__name__, detail=str(exc)[:160]))

    @abstractmethod
    async def get_stream_url(self, username: str) -> str | None:
        """Devuelve la URL del playlist .m3u8 si el modelo está en directo, o None si está offline."""

    @staticmethod
    def _extract_attr(line: str, attr_name: str) -> str | None:
        """Extrae el valor de un atributo de una etiqueta HLS (con o sin comillas)."""
        match = re.search(rf'{re.escape(attr_name)}=(?:"([^"]+)"|([^,\s]+))', line)
        if not match:
            return None
        return match.group(1) if match.group(1) is not None else match.group(2)

    @staticmethod
    def _decrypt_mouflon_v2_url(url: str, secret: str) -> str:
        """Descifra los tokens ofuscados de Mouflon V2 en segmentos fMP4."""
        pattern = re.compile(r'_([^_]+)_(\d+(?:_part\d+)?)\.mp4(?P<suffix>[?#].*)?$')
        m = pattern.search(url)
        if not m:
            return url
        obf_token = m.group(1)

        rev = obf_token[::-1]
        missing_padding = len(rev) % 4
        if missing_padding:
            rev += "=" * (4 - missing_padding)

        try:
            raw_bytes = base64.b64decode(rev)
            key_hash = hashlib.sha256(secret.encode("utf-8")).digest()
            dec_bytes = bytes([b ^ key_hash[i % len(key_hash)] for i, b in enumerate(raw_bytes)])
            decrypted_token = dec_bytes.decode("utf-8")
            return pattern.sub(
                lambda match: (f"_{decrypted_token}_{match.group(2)}.mp4"
                               f"{match.group('suffix') or ''}"),
                url,
            )
        except Exception:
            return url

    def _parse_stream_variants(self, master_url: str, text: str) -> tuple[list[dict], dict[str, list[tuple[bool, str]]]]:
        """Variantes de vídeo de una lista maestra HLS (mejor primero) y grupos de audio.

        Cada variante: url, bandwidth, width, height y audio_group. No hace peticiones.
        """
        audio_groups: dict[str, list[tuple[bool, str]]] = {}
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in lines:
            if line.startswith("#EXT-X-MEDIA:") and self._extract_attr(line, "TYPE") == "AUDIO":
                group_id = self._extract_attr(line, "GROUP-ID")
                uri = self._extract_attr(line, "URI")
                if group_id and uri:
                    is_default = self._extract_attr(line, "DEFAULT") == "YES"
                    audio_groups.setdefault(group_id, []).append((is_default, urljoin(master_url, uri)))

        variants: list[dict] = []
        for i, line in enumerate(lines):
            if not line.startswith("#EXT-X-STREAM-INF") or i + 1 >= len(lines):
                continue
            try:
                bandwidth = int((self._extract_attr(line, "BANDWIDTH") or "0").split(":", 1)[0])
            except ValueError:
                bandwidth = 0
            width = height = None
            resolution = self._extract_attr(line, "RESOLUTION")
            if resolution and "x" in resolution.lower():
                try:
                    width, height = (int(x) for x in resolution.lower().split("x", 1))
                except ValueError:
                    width = height = None
            variants.append({
                "url": urljoin(master_url, lines[i + 1]),
                "bandwidth": bandwidth,
                "width": width,
                "height": height,
                "audio_group": self._extract_attr(line, "AUDIO"),
            })
        # La resolución manda: la variante con más bitrate no siempre es la de mejor calidad
        # (Stripchat puede anunciar menos bitrate en la más alta). El bitrate desempata y ordena
        # cuando la lista no trae RESOLUTION.
        variants.sort(key=lambda v: (v["height"] or 0, v["width"] or 0, v["bandwidth"]), reverse=True)
        return variants, audio_groups

    @staticmethod
    def _variant_quality_key(variant: dict, quality: str) -> tuple:
        h = variant.get("height") or 0
        w = variant.get("width") or 0
        bw = variant.get("bandwidth") or 0
        if str(quality or "").strip().lower() == "bitrate":
            return (bw, h, w)
        return (h, w, bw)

    def _variant_is_better(self, new: dict | None, current: dict | None, quality: str) -> bool:
        if not new:
            return False
        if not current:
            return True
        try:
            return self._variant_quality_key(new, quality) > self._variant_quality_key(current, quality)
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _quality_order(variants: list[dict], quality: str) -> list[dict]:
        """Variantes en el orden que pide el ajuste `recording_quality`.

        - `best` (por defecto): mayor resolución.
        - `bitrate`: mayor bitrate anunciado.
        - `720p`, `1080p`...: tope de altura; si todas lo superan, la más pequeña.
        """
        q = (quality or "best").strip().lower()
        if not variants or q == "best":
            return list(variants)
        if q == "bitrate":
            return sorted(variants, key=lambda v: (v["bandwidth"], v["height"] or 0), reverse=True)
        m = re.fullmatch(r"(\d{3,4})p?", q)
        if m:
            cap = int(m.group(1))
            fits = [v for v in variants if (v["height"] or 0) <= cap]
            if fits:
                return fits  # ya vienen de mejor a peor
            return sorted(variants, key=lambda v: (v["height"] or 0, v["bandwidth"]))
        return list(variants)

    async def _resolve_playlists(
        self, master_url: str, text: str | None = None, out_variants: list | None = None,
        out_result: dict | None = None,
    ) -> PlaylistResolution:
        """Resuelve la variante de vídeo de mayor resolución y su playlist de audio.

        El resultado es por llamada (no depende de atributos compartidos del conector), para
        que dos grabaciones o el visor resolviendo a la vez no se pisen `ok`, variantes ni
        la clave Mouflon. `last_master_variants` y `out_variants`/`out_result` se mantienen
        como compatibilidad/diagnóstico.
        """
        variants_found: list[dict] = []
        expired = False
        secret: str | None = None
        http_status = 0

        def _result(video_url: str, audio_url: str | None = None, ok: bool = True) -> PlaylistResolution:
            res = PlaylistResolution(
                video_url, audio_url, list(variants_found), ok, expired, secret, http_status
            )
            if out_variants is not None and ok:
                out_variants.extend(res.variants)
            if out_result is not None:
                out_result["ok"] = ok
                out_result["expired"] = expired
                out_result["http_status"] = http_status
            return res

        self.last_master_variants = []
        self.last_resolve_ok = False
        if not text:
            parsed_master = urlparse(master_url)
            headers = {
                **self.headers,
                "Referer": f"{parsed_master.scheme}://{parsed_master.netloc}/",
                "Origin": f"{parsed_master.scheme}://{parsed_master.netloc}",
            }

            try:
                status, _, body = await self._media_fetch(master_url, headers, timeout=15)
                http_status = status
                if status != 200:
                    expired = status in EXPIRED_PLAYLIST_STATUSES
                    if status not in (404, 410):
                        # 404/410 en la lista maestra suele ser una emisión terminada o una
                        # página que aún no refleja el fin del directo: no es un error ruidoso.
                        print(i18n.tr("[!] Error HTTP {status} al solicitar master playlist: {url}",
                                      status=status, url=redact_url(master_url)))
                    return _result(master_url, ok=False)
                text = body.decode("utf-8", "replace")
            except Exception as exc:
                print(i18n.tr("[!] Excepción de red al resolver master playlist: {exc}",
                              exc=exc))
                return _result(master_url, ok=False)

        if not text or "#EXTM3U" not in text:
            print(i18n.tr("[!] Respuesta no válida como HLS (#EXTM3U ausente): {url}",
                          url=redact_url(master_url)))
            return _result(master_url, ok=False)
        if not await hls_playlist_urls_allowed(text, master_url, validate=safe_remote_url):
            print(i18n.tr("[!] Lista HLS con destino no permitido: {url}",
                          url=redact_url(master_url)))
            return _result(master_url, ok=False)
        self.last_resolve_ok = True

        # Detectar tokens Mouflon PSCH en master playlist (secreto local de esta llamada)
        mouflon_schemes = re.findall(r"^#EXT-X-MOUFLON:PSCH:([^:\r\n]+):([^\r\n]+)", text, re.MULTILINE)
        matched_scheme = None
        matched_key = None
        for scheme_ver, key_id in mouflon_schemes:
            if key_id in KNOWN_MOUFLON_KEYS:
                matched_scheme = scheme_ver
                matched_key = key_id
                secret = KNOWN_MOUFLON_KEYS[key_id]
                break

        if not matched_key and mouflon_schemes:
            # Fallback a la primera clave conocida si ninguna coincidió exactamente
            matched_scheme = mouflon_schemes[0][0]
            matched_key = "NTK9aqcLmNFMWrpQ"
            secret = KNOWN_MOUFLON_KEYS.get(matched_key)
        if secret:
            self._mouflon_secret = secret

        if "#EXT-X-STREAM-INF" not in text:
            # No es multivariante, devolver la URL original con tokens si aplica
            final_url = master_url
            if matched_scheme and matched_key:
                p = urlparse(final_url)
                qs = parse_qs(p.query)
                qs["psch"] = [matched_scheme]
                qs["pkey"] = [matched_key]
                final_url = urlunparse(p._replace(query=urlencode(qs, doseq=True)))
            return _result(final_url)

        variants, audio_groups = self._parse_stream_variants(master_url, text)

        # Inyectar parámetros anti-adblock en todas las variantes (el visor puede pedir otra)
        if matched_scheme and matched_key:
            for v in variants:
                p = urlparse(v["url"])
                qs = parse_qs(p.query)
                qs["psch"] = [matched_scheme]
                qs["pkey"] = [matched_key]
                if "playlistType" not in qs:
                    qs["playlistType"] = ["standard"]
                if "preferredVideoCodec" not in qs:
                    qs["preferredVideoCodec"] = ["h264"]
                v["url"] = urlunparse(p._replace(query=urlencode(qs, doseq=True)))

        audio_for_group: dict[str, str] = {}
        for group_id, candidates in audio_groups.items():
            default_matches = [url for is_def, url in candidates if is_def]
            audio_for_group[group_id] = default_matches[0] if default_matches else candidates[0][1]
        for v in variants:
            v["audio_url"] = audio_for_group.get(str(v.get("audio_group") or ""))

        variants_found = list(variants)
        self.last_master_variants = variants
        ordered = self._quality_order(variants, recording_quality(self.settings))
        best = ordered[0] if ordered else {"url": master_url, "audio_group": None}
        best_video_url = best["url"]
        best_audio_group = best.get("audio_group")
        audio_url = audio_for_group.get(best_audio_group) if best_audio_group else None

        return _result(best_video_url, audio_url)

    def live_rewrite(self, text: str, playlist_url: str,
                     mouflon_secret: str | None = None) -> str | None:
        """Convierte una media playlist en una que un reproductor externo (mpv) puede seguir:
        segmentos con su dirección real (Mouflon descifrado) y rutas absolutas. None si es el
        anuncio previo o no es una lista válida."""
        if not text or "#EXTM3U" not in text or "#EXT-X-MOUFLON-ADVERT" in text:
            return None
        skip = ("#EXT-X-MOUFLON", "#EXT-X-PART", "#EXT-X-PRELOAD-HINT", "#EXT-X-SERVER-CONTROL",
                "#EXT-X-RENDITION-REPORT", "#EXT-X-SKIP", "#EXT-X-PART-INF")
        out: list[str] = []
        secret = mouflon_secret if mouflon_secret is not None else getattr(self, "_mouflon_secret", None)
        pending: str | None = None
        segments = 0
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#EXT-X-MOUFLON:URI:"):
                pending = line[len("#EXT-X-MOUFLON:URI:"):].strip()
                continue
            if line.startswith(skip):
                continue
            if line.startswith("#EXT-X-MAP:"):
                uri = self._extract_attr(line, "URI")
                if uri:
                    line = line.replace(f'URI="{uri}"', f'URI="{urljoin(playlist_url, uri)}"')
                out.append(line)
                continue
            if line.startswith("#"):
                out.append(line)
                continue
            uri = pending or line
            pending = None
            if secret and ".mp4" in uri:
                uri = self._decrypt_mouflon_v2_url(uri, secret)
            out.append(urljoin(playlist_url, uri))
            segments += 1
        if not segments:
            return None
        rewritten = "\n".join(out) + "\n"
        # Comprobación síncrona de hosts/IP literales antes de servirla a otro proceso.
        # hls_embedded_urls falla cerrado (ValueError) ante líneas mal formadas.
        try:
            embedded = hls_embedded_urls(rewritten, playlist_url)
        except ValueError:
            return None
        if any(not url_literal_allowed(u) for u in embedded):
            return None
        return rewritten

    async def live_playlist_url(self, stream_url: str) -> str | None:
        """Variante concreta (con los parámetros anti-anuncios) para verla en directo, o None si
        la plataforma no la necesita y el reproductor puede abrir la dirección tal cual."""
        return None

    async def _download_bytes_result(self, url: str, dest_file: Path) -> tuple[bool, str]:
        """Descarga un fragmento y devuelve (ok, motivo del fallo).

        Se valida antes de escribir y el archivo se publica con un rename atómico: un corte a
        mitad (red, disco, cierre de la app) no puede dejar un .mp4/.ts truncado que luego se
        una al vídeo final como si estuviera completo.
        """
        parsed = urlparse(url)
        headers = {
            **self.headers,
            "Referer": f"{parsed.scheme}://{parsed.netloc}/",
            "Origin": f"{parsed.scheme}://{parsed.netloc}",
        }
        tmp_file = dest_file.with_name(dest_file.name + ".part")
        try:
            status, content_type, data = await self._media_fetch(url, headers, timeout=20)
            if status != 200:
                return False, (f"HTTP {status}" if status else i18n.tr("sin respuesta (red o tiempo de espera)"))
            content_type = (content_type or "").strip().lower()
            if not isinstance(data, (bytes, bytearray)):
                return False, i18n.tr("la respuesta no es binaria")
            size = len(data)
            if any(bad in content_type for bad in
                   ("html", "text/", "json", "xml", "javascript")):
                return False, i18n.tr("tipo de contenido no multimedia ({content_type})",
                                      content_type=content_type)
            if size > MAX_SEGMENT_BYTES:
                return False, i18n.tr("fragmento demasiado grande ({size} bytes)", size=size)
            if size < 100:
                return False, i18n.tr("fragmento vac\u00edo o demasiado corto ({size} bytes)", size=size)

            # Descartar respuestas de error HTML/JSON disfrazadas de v\u00eddeo
            head_sample = bytes(data[:512]).lstrip().lower()
            if (b"<!doctype" in head_sample or b"<html" in head_sample
                    or b"<error" in head_sample or b"<body" in head_sample
                    or head_sample.startswith(b"{")):
                return False, i18n.tr("la respuesta es HTML, no v\u00eddeo")
            # Una playlist (p. ej. el anuncio previo de Stripchat) no es v\u00eddeo
            if head_sample[:7] == b"#EXTM3U":
                return False, i18n.tr("la respuesta es una lista HLS, no un fragmento")

            # Verificaci\u00f3n de integridad elemental para contenedores multimedia
            dest_suffix = dest_file.suffix.lower()
            if dest_suffix == ".ts":
                why = _ts_validation_error(data)
                if why:
                    return False, why
            elif dest_suffix in (".mp4", ".m4s"):
                why = _mp4_validation_error(data)
                if why:
                    return False, why

            # En otro hilo: con muchas grabaciones a la vez, escribir aquí paraba el motor segundos.
            # Todo el par escribir+rename va junto; si cancelan la tarea se espera a que el hilo
            # termine para no dejar un .part huérfano ni una escritura viva al renderizar.
            def _write_atomic() -> None:
                parent = dest_file.parent
                if not parent.is_dir():
                    parent.mkdir(parents=True, exist_ok=True)
                tmp_file.write_bytes(data)
                os.replace(tmp_file, dest_file)

            loop = asyncio.get_running_loop()
            write_future = loop.run_in_executor(None, _write_atomic)
            try:
                await asyncio.shield(write_future)
            except asyncio.CancelledError:
                try:
                    await write_future
                except Exception:
                    pass
                try:
                    tmp_file.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            return True, ""
        except Exception as exc:
            try:
                await asyncio.to_thread(tmp_file.unlink, missing_ok=True)
            except Exception:
                pass
            text = str(exc).strip()
            detail = f"{type(exc).__name__}: {text[:120]}" if text else type(exc).__name__
            return False, detail

    async def _download_bytes(self, url: str, dest_file: Path) -> bool:
        """Descarga un fragmento verificando que no sea HTML ni respuesta errónea."""
        ok, _ = await self._download_bytes_result(url, dest_file)
        return ok

    async def _poll_playlist(
        self,
        playlist_url: str,
        target_dir: Path,
        grace_period: float,
        poll_interval: float,
        stop_event: asyncio.Event | None = None,
        expected_resolution: tuple[int, int] | None = None,
        outcome: dict | None = None,
        mouflon_secret: str | None = None,
        drain_timeout: float = 3.0,
    ) -> int:
        """Descarga los segmentos de una lista. Devuelve cuántos segmentos reales bajó.

        Cada segmento se identifica por su número de secuencia HLS (no por la URL: el CDN puede
        cambiar el token de la misma secuencia entre refrescos). Las descargas van en paralelo y
        acotadas para no bloquear el refresco de la lista: si una falla, se reintenta mientras
        siga en la ventana del HLS sin retrasar a los demás segmentos.

        Cuando una secuencia sale de la ventana sin haberse descargado, se registra un aviso con
        el nombre de la sesión, la pista, la secuencia y el motivo: es un hueco real en la
        grabación (y en el MP4 final) y no debe quedar solo en el silencio.
        """
        target_dir.mkdir(parents=True, exist_ok=True)
        loop = asyncio.get_running_loop()
        session_name = target_dir.parent.name if target_dir.name in ("video", "audio") else target_dir.name
        track = target_dir.name if target_dir.name in ("video", "audio") else "medios"
        track_label = i18n.tr("vídeo" if track == "video" else ("audio" if track == "audio" else "medios"))

        parsed_pl = urlparse(playlist_url)
        headers = {
            **self.headers,
            "Referer": f"{parsed_pl.scheme}://{parsed_pl.netloc}/",
            "Origin": f"{parsed_pl.scheme}://{parsed_pl.netloc}",
        }

        secret = mouflon_secret if mouflon_secret is not None else getattr(self, "_mouflon_secret", None)
        states: dict[int, dict] = {}
        active: dict[int, asyncio.Task] = {}
        next_expected_seq: int | None = None
        max_seq_seen: int | None = None
        next_file_index = 1
        anon_seq: dict[str, int] = {}
        next_anon = 0
        last_raw_seq: int | None = None
        seq_offset = 0
        stale_refresh_logged = False
        real_segments_count = 0
        missing_count = 0
        recovered_count = 0
        retry_logged = 0
        hidden_gaps = 0
        hidden_retries = 0
        expired_errors = 0
        last_new_segment_time = loop.time()
        max_parallel = 2

        def ensure_state(seq: int, url: str, dur: float | None, fmp4: bool) -> dict:
            nonlocal next_file_index, max_seq_seen
            st = states.get(seq)
            if st is None:
                st = {"state": "pending", "url": url, "dur": dur, "attempts": 0,
                      "next_try": 0.0, "last_error": "", "fail_logged": False,
                      "fmp4": fmp4, "file": next_file_index}
                next_file_index += 1
                states[seq] = st
                if max_seq_seen is None or seq > max_seq_seen:
                    max_seq_seen = seq
            return st

        def declare_missing(seq: int, reason: str) -> None:
            nonlocal missing_count, hidden_gaps
            st = ensure_state(seq, "", None, False)
            if st["state"] in ("done", "missing"):
                return
            st["state"] = "missing"
            missing_count += 1
            # Un directo inestable puede perder decenas de segmentos seguidos: se
            # detallan los primeros y el resto se resume al final (sin ocultar el total).
            if missing_count > 3:
                hidden_gaps += 1
                return
            dur = f", ~{st['dur']:.1f}s" if st.get("dur") else ""
            why = i18n.tr(reason or st.get("last_error") or "no disponible")
            print(i18n.tr("[aviso] {session}: hueco de continuidad en {track}: "
                          "falta el segmento {seq}{dur} ({why})",
                          session=session_name, track=track_label, seq=seq, dur=dur, why=why))

        def schedule_segment(seq: int) -> None:
            nonlocal last_new_segment_time, real_segments_count, recovered_count
            st = states[seq]
            fmp4 = bool(st.get("fmp4")) or _is_fmp4_url(st["url"])
            ext = ".mp4" if fmp4 else ".ts"
            dest = target_dir / f"{st['file']:06d}{ext}"
            url = st["url"]

            async def run() -> tuple[bool, str]:
                return await self._download_bytes_result(url, dest)

            task = asyncio.create_task(run())
            active[seq] = task

            def done(t: asyncio.Task) -> None:
                nonlocal last_new_segment_time, real_segments_count, recovered_count, retry_logged, hidden_retries
                active.pop(seq, None)
                current = states.get(seq)
                if current is None or current["state"] == "missing":
                    return
                try:
                    ok, reason = t.result()
                except asyncio.CancelledError:
                    return
                except Exception as exc:
                    ok, reason = False, (str(exc).strip() or type(exc).__name__)
                now = loop.time()
                if ok:
                    current["state"] = "done"
                    real_segments_count += 1
                    last_new_segment_time = now
                    if current["attempts"]:
                        recovered_count += 1
                        print(i18n.tr("[i] {session}: segmento de {track} {seq} recuperado "
                                      "tras {attempts} intento(s)",
                                      session=session_name, track=track_label, seq=seq,
                                      attempts=current['attempts']))
                else:
                    current["attempts"] += 1
                    current["last_error"] = reason
                    delay = min(8.0, max(0.02, poll_interval) * (2 ** min(current["attempts"] - 1, 5)))
                    current["next_try"] = now + delay
                    if not current.get("fail_logged"):
                        current["fail_logged"] = True
                        if retry_logged < 3:
                            retry_logged += 1
                            print(i18n.tr("[aviso] {session}: fallo al bajar el segmento de {track} "
                                          "{seq} ({reason}); se reintenta mientras siga en la lista",
                                          session=session_name, track=track_label, seq=seq,
                                          reason=i18n.tr(reason)))
                        else:
                            hidden_retries += 1

            task.add_done_callback(done)

        init_url: str | None = None
        init_dest: Path | None = None
        init_done = False
        init_task: asyncio.Task | None = None
        init_generation = 0
        init_attempts = 0
        init_next_try = 0.0
        init_last_error = ""
        init_logged = False
        resolution_checked = False

        def schedule_init(url: str) -> None:
            nonlocal init_task, init_done, init_attempts, init_next_try, init_last_error, init_logged, resolution_checked
            ext = _init_extension(url)
            dest = target_dir / f"000000_init{ext}"
            generation = init_generation

            async def run() -> tuple[bool, str]:
                return await self._download_bytes_result(url, dest)

            task = asyncio.create_task(run())
            init_task = task

            def done(t: asyncio.Task) -> None:
                nonlocal init_task, init_done, init_attempts, init_next_try, init_last_error, init_logged, resolution_checked
                if init_task is t:
                    init_task = None
                if generation != init_generation:
                    return  # inicio obsoleto: otra URL lo sustituyó
                try:
                    ok, reason = t.result()
                except asyncio.CancelledError:
                    return
                except Exception as exc:
                    ok, reason = False, (str(exc).strip() or type(exc).__name__)
                if ok:
                    init_done = True
                    if init_logged:
                        print(i18n.tr("[i] {session}: segmento de inicio de {track} descargado",
                                      session=session_name, track=track_label))
                    if expected_resolution and not resolution_checked:
                        resolution_checked = True

                        async def _check_resolution() -> None:
                            try:
                                raw = await asyncio.to_thread(dest.read_bytes)
                                real = await asyncio.to_thread(init_resolution, raw)
                            except OSError:
                                real = None
                            if real and tuple(real) != tuple(expected_resolution):
                                print(i18n.tr("[!] {session}: la lista anuncia {ew}x{eh} pero la emisión "
                                              "real es {rw}x{rh}: se graba la calidad real",
                                              session=session_name, ew=expected_resolution[0],
                                              eh=expected_resolution[1], rw=real[0], rh=real[1]))

                        asyncio.create_task(_check_resolution())
                else:
                    init_attempts += 1
                    init_last_error = reason
                    init_next_try = loop.time() + min(8.0, max(0.05, poll_interval) * (2 ** min(init_attempts - 1, 4)))
                    if not init_logged:
                        init_logged = True
                        print(i18n.tr("[aviso] {session}: fallo al bajar el inicio de {track} "
                                      "({reason}); se reintenta",
                                      session=session_name, track=track_label,
                                      reason=i18n.tr(reason)))

            task.add_done_callback(done)

        http_errors = 0
        playlist_fail_logged = False
        cancelled = False
        if outcome is not None:
            outcome["expired"] = False

        def _remove_parts() -> None:
            for part in target_dir.glob("*.part"):
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    pass

        async def _pause_poll() -> None:
            if stop_event is not None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(poll_interval)

        try:
            while True:
                if stop_event and stop_event.is_set():
                    break
                now = loop.time()
                if (now - last_new_segment_time) > grace_period:
                    break

                try:
                    status, _, body = await self._media_fetch(playlist_url, headers, timeout=15)
                except Exception:
                    status, body = 0, b""
                if status != 200:
                    http_errors += 1
                    expired_status = status in EXPIRED_PLAYLIST_STATUSES
                    quiet_expiry = real_segments_count > 0 and expired_status
                    if expired_status:
                        expired_errors += 1
                    if not playlist_fail_logged and not quiet_expiry:
                        playlist_fail_logged = True
                        why = f"HTTP {status}" if status else i18n.tr("sin respuesta (red o tiempo de espera)")
                        print(i18n.tr("[aviso] {session}: la lista de {track} devolvió {why}; se reintenta",
                                      session=session_name, track=track_label, why=why))
                    # El CDN caduca o agota el enlace de la lista (403/404): no insistir con la
                    # misma URL ni esperar la gracia entera. Se pide otro enlace al momento.
                    if expired_status and (
                        (real_segments_count > 0 and expired_errors >= 2)
                        or (real_segments_count == 0 and http_errors >= 2)
                    ):
                        if outcome is not None:
                            outcome["expired"] = True
                        if real_segments_count > 0 or max_seq_seen is not None:
                            print(i18n.tr("[i] {session}: la lista de {track} devolvió HTTP {status}; "
                                          "se renueva el enlace de la emisión",
                                          session=session_name, track=track_label, status=status))
                        else:
                            print(i18n.tr("[i] {session}: la lista de {track} devolvió HTTP {status}; "
                                          "se pide un enlace nuevo",
                                          session=session_name, track=track_label, status=status))
                        break
                    if http_errors >= 5 and real_segments_count == 0 and not active:
                        print(i18n.tr("[!] La lista de {track} responde HTTP {status}: se deja de intentar ({url})",
                                      track=track_label, status=status, url=redact_url(playlist_url)[:90]))
                        break
                    if stop_event is not None:
                        try:
                            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
                        except asyncio.TimeoutError:
                            pass
                    else:
                        await _pause_poll()
                    continue
                playlist_text = body.decode("utf-8", "replace")
                if not playlist_text or "#EXTM3U" not in playlist_text:
                    # Un 200 con HTML/WAF no es una lista válida: no resetea los contadores
                    # de caducidad y cuenta como fallo para no quemar toda la gracia.
                    http_errors += 1
                    if not playlist_fail_logged:
                        playlist_fail_logged = True
                        why = i18n.tr("respuesta no válida como HLS (#EXTM3U ausente)")
                        print(i18n.tr("[aviso] {session}: la lista de {track} devolvió {why}; se reintenta",
                                      session=session_name, track=track_label, why=why))
                    if http_errors >= 5 and real_segments_count == 0 and not active:
                        print(i18n.tr("[!] La lista de {track} responde HTTP {status}: se deja de intentar ({url})",
                                      track=track_label, status=status, url=redact_url(playlist_url)[:90]))
                        break
                    await _pause_poll()
                    continue

                http_errors = 0
                expired_errors = 0
                if playlist_fail_logged:
                    playlist_fail_logged = False
                    print(i18n.tr("[i] {session}: la lista de {track} vuelve a responder",
                                  session=session_name, track=track_label))

                if not await hls_playlist_urls_allowed(
                    playlist_text, playlist_url, validate=safe_remote_url
                ):
                    print(i18n.tr("[!] {session}: la lista de {track} contiene una URL no permitida; "
                                  "se corta la captura",
                                  session=session_name, track=track_label))
                    break

                # Si nos dan una master playlist (lista de calidades), pasar a la mejor variante
                if "#EXT-X-STREAM-INF" in playlist_text:
                    resolution = await self._resolve_playlists(playlist_url, playlist_text)
                    if resolution.mouflon_secret:
                        secret = resolution.mouflon_secret
                    if resolution.video_url and resolution.video_url != playlist_url:
                        playlist_url = resolution.video_url
                        parsed_pl = urlparse(playlist_url)
                        headers = {
                            **self.headers,
                            "Referer": f"{parsed_pl.scheme}://{parsed_pl.netloc}/",
                            "Origin": f"{parsed_pl.scheme}://{parsed_pl.netloc}",
                        }
                    await _pause_poll()
                    continue

                # Si devuelve anuncio pre-roll (#EXT-X-MOUFLON-ADVERT), esperar a que pase al directo real
                if "#EXT-X-MOUFLON-ADVERT" in playlist_text:
                    await _pause_poll()
                    continue

                lines = [line.strip() for line in playlist_text.splitlines() if line.strip()]
                media_seq: int | None = None
                has_map = False
                new_init: str | None = None
                for line in lines:
                    if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
                        try:
                            media_seq = int(line.split(":", 1)[1].strip())
                        except ValueError:
                            media_seq = None
                    elif line.startswith("#EXT-X-MAP:"):
                        has_map = True
                        init_uri = self._extract_attr(line, "URI")
                        if init_uri:
                            new_init = urljoin(playlist_url, init_uri)
                if new_init and not init_done and new_init != init_url:
                    if init_url:
                        print(i18n.tr("[i] {session}: cambia la dirección del segmento de inicio de "
                                      "{track}; se reintenta con la nueva",
                                      session=session_name, track=track_label))
                    old_init_task = init_task
                    init_task = None
                    init_generation += 1
                    if old_init_task is not None:
                        if not old_init_task.done():
                            old_init_task.cancel()
                        await asyncio.gather(old_init_task, return_exceptions=True)
                    init_url = new_init
                    init_attempts = 0
                    init_next_try = 0.0

                raw_entries: list[tuple[str, float | None]] = []
                has_mouflon_uris = any(l.startswith("#EXT-X-MOUFLON:URI:") for l in lines)
                pending_dur: float | None = None
                if has_mouflon_uris:
                    for line in lines:
                        if line.startswith("#EXTINF:"):
                            try:
                                pending_dur = float(line.split(":", 1)[1].split(",", 1)[0])
                            except ValueError:
                                pending_dur = None
                        if line.startswith("#EXT-X-MOUFLON:URI:"):
                            cand = line.replace("#EXT-X-MOUFLON:URI:", "", 1).strip()
                            cand_path = _url_path_lower(urljoin(playlist_url, cand)) if cand else ""
                            if cand and not cand_path.endswith("media.mp4") and ".m3u8" not in cand_path:
                                processed = cand
                                if secret and ".mp4" in _url_path_lower(cand):
                                    processed = self._decrypt_mouflon_v2_url(cand, secret)
                                raw_entries.append((urljoin(playlist_url, processed), pending_dur))
                                pending_dur = None
                else:
                    for line in lines:
                        if line.startswith("#EXTINF:"):
                            try:
                                pending_dur = float(line.split(":", 1)[1].split(",", 1)[0])
                            except ValueError:
                                pending_dur = None
                        elif not line.startswith("#"):
                            cand = line.strip()
                            # ignorar sub-playlists (.m3u8) y el placeholder media.mp4 (solo la ruta)
                            cand_path = _url_path_lower(urljoin(playlist_url, cand)) if cand else ""
                            if cand and not cand_path.endswith("media.mp4") and ".m3u8" not in cand_path:
                                processed = cand
                                if secret and ".mp4" in _url_path_lower(cand):
                                    processed = self._decrypt_mouflon_v2_url(cand, secret)
                                raw_entries.append((urljoin(playlist_url, processed), pending_dur))
                                pending_dur = None

                entries: list[tuple[int, str, float | None]] = []
                if media_seq is not None:
                    regressed = (
                        last_raw_seq is not None and media_seq < last_raw_seq
                        and max_seq_seen is not None
                    )
                    stale = regressed and media_seq >= last_raw_seq - max(1, len(raw_entries))
                    if stale:
                        # Un nodo del CDN sirve una copia anterior de la lista: si el retroceso
                        # es de una ventana cercana, se ignora en vez de renumerar y duplicar.
                        if not stale_refresh_logged:
                            stale_refresh_logged = True
                            print(i18n.tr("[aviso] {session}: la lista de {track} llega atrasada "
                                          "(secuencia {seq}); se ignora este refresco",
                                          session=session_name, track=track_label, seq=media_seq))
                    else:
                        stale_refresh_logged = False
                        if regressed:
                            # La lista retrocede de verdad (reinicio del directo): se sigue
                            # numerando por encima de lo ya visto para no pisar archivos.
                            seq_offset = (max_seq_seen + 1) - media_seq
                            print(i18n.tr("[aviso] {session}: la lista de {track} retrocede a la secuencia "
                                          "{seq} (posible reinicio de la emisión); se continúa la numeración",
                                          session=session_name, track=track_label, seq=media_seq))
                        if last_raw_seq is None or media_seq > last_raw_seq or regressed:
                            last_raw_seq = media_seq
                        for i, (url, dur) in enumerate(raw_entries):
                            entries.append((media_seq + i + seq_offset, url, dur))
                else:
                    stale_refresh_logged = False
                    current_keys: set[str] = set()
                    for url, dur in raw_entries:
                        pu = urlparse(url)
                        key = f"{pu.scheme}://{pu.netloc}{pu.path}"
                        current_keys.add(key)
                        seq = anon_seq.get(key)
                        if seq is None:
                            seq = next_anon
                            next_anon += 1
                            anon_seq[key] = seq
                        entries.append((seq, url, dur))
                    # La lista sin MEDIA-SEQUENCE manda solo su ventana actual: no guardar
                    # URLs antiguas indefinidamente.
                    for old_key in list(anon_seq):
                        if old_key not in current_keys:
                            anon_seq.pop(old_key, None)

                if not entries:
                    if stop_event is not None:
                        try:
                            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
                        except asyncio.TimeoutError:
                            pass
                    else:
                        await _pause_poll()
                    continue

                min_seq = min(e[0] for e in entries)
                if next_expected_seq is None:
                    next_expected_seq = min_seq
                # La ventana de la lista ya pasó por secuencias sin descargar: huecos reales.
                elif min_seq > next_expected_seq:
                    gap = min_seq - next_expected_seq
                    if gap > MAX_GAP_STATES:
                        existing = [s for s in list(states) if next_expected_seq <= s < min_seq]
                        for skipped in existing:
                            st = states[skipped]
                            if st["state"] == "pending" and skipped not in active:
                                declare_missing(skipped, "la lista ya no lo incluye")
                        unaccounted = gap - len(existing)
                        if unaccounted > 0:
                            missing_count += unaccounted
                            hidden_gaps += unaccounted
                            print(i18n.tr("[aviso] {session}: salto grande en {track}: se perdieron "
                                          "{n} segmento(s) (secuencias {a}-{b})",
                                          session=session_name, track=track_label, n=unaccounted,
                                          a=next_expected_seq, b=min_seq - 1))
                        next_expected_seq = min_seq
                    else:
                        for skipped in range(next_expected_seq, min_seq):
                            st = states.get(skipped)
                            if st is None:
                                declare_missing(skipped, "la secuencia nunca llegó a estar disponible")
                            elif st["state"] == "pending" and skipped not in active:
                                declare_missing(skipped, "la lista ya no lo incluye")
                        next_expected_seq = min_seq

                for seq, url, dur in entries:
                    had = seq in states
                    st = ensure_state(
                        seq, url, dur,
                        _is_fmp4_url(url, has_map),
                    )
                    if had and st["state"] == "pending":
                        if url != st["url"]:
                            # Token nuevo para la misma secuencia: se puede reintentar ya.
                            st["url"] = url
                            st["next_try"] = 0.0
                        if dur:
                            st["dur"] = dur
                        if has_map:
                            st["fmp4"] = True

                # Secuencias antiguas que siguen pendientes cuando la ventana ya avanzó.
                for seq, st in list(states.items()):
                    if seq < min_seq and st["state"] == "pending" and seq not in active:
                        declare_missing(seq, "la lista ya no lo incluye")

                now = loop.time()
                if init_url and not init_done and init_task is None and now >= init_next_try:
                    schedule_init(init_url)

                ready = sorted(
                    seq for seq, st in states.items()
                    if st["state"] == "pending" and seq not in active and loop.time() >= st["next_try"]
                )
                for seq in ready:
                    if len(active) >= max_parallel:
                        break
                    schedule_segment(seq)

                # Podar estados ya cerrados que quedaron fuera de la ventana actual.
                for old_seq in [seq for seq, st in states.items()
                                if seq < min_seq and seq not in active
                                and st["state"] in ("done", "missing")]:
                    states.pop(old_seq, None)

                if stop_event is not None:
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
                    except asyncio.TimeoutError:
                        pass
                else:
                    await _pause_poll()

        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            pending_tasks = list(active.values())
            if pending_tasks:
                if not cancelled:
                    await asyncio.wait(pending_tasks, timeout=drain_timeout)
                for child in pending_tasks:
                    if not child.done():
                        child.cancel()
                await asyncio.gather(*pending_tasks, return_exceptions=True)
            current_init = init_task
            init_generation += 1
            if current_init is not None:
                if not cancelled and not current_init.done():
                    await asyncio.wait([current_init], timeout=2.0)
                if not current_init.done():
                    current_init.cancel()
                await asyncio.gather(current_init, return_exceptions=True)
            try:
                await asyncio.to_thread(_remove_parts)
            except Exception:
                pass
            if not cancelled and not (stop_event and stop_event.is_set()):
                for seq, st in list(states.items()):
                    if st["state"] == "pending":
                        why = st.get("last_error") or i18n.tr(
                            "no se llegó a intentar" if not st.get("attempts") else "desconocido"
                        )
                        declare_missing(seq, i18n.tr("sin descargar al cerrar la sesión: {why}", why=why))
                if init_url and not init_done:
                    print(i18n.tr("[!] {session}: no se pudo descargar el segmento de inicio de "
                                  "{track} ({reason}): el vídeo no se podrá unir",
                                  session=session_name, track=track_label,
                                  reason=i18n.tr(init_last_error or "sin respuesta")))
            if recovered_count or missing_count:
                print(i18n.tr("[i] {session} ({track}): {real} segmento(s) descargado(s), "
                              "{recovered} recuperado(s) tras fallo, {missing} perdido(s)",
                              session=session_name, track=track_label, real=real_segments_count,
                              recovered=recovered_count, missing=missing_count))
            if hidden_gaps or hidden_retries:
                if hidden_gaps:
                    print(i18n.tr("[i] {session} ({track}): {hidden} aviso(s) de hueco de continuidad resumidos en el total de {missing} perdido(s)",
                                  session=session_name, track=track_label, hidden=hidden_gaps,
                                  missing=missing_count))
                if hidden_retries:
                    print(i18n.tr("[i] {session} ({track}): {hidden} aviso(s) repetidos de descarga se resumen en el total",
                                  session=session_name, track=track_label, hidden=hidden_retries))
        return real_segments_count

    async def record_stream(
        self,
        stream_url: str,
        session_dir: Path,
        stop_event: asyncio.Event | None = None,
    ) -> Path:
        video_dir = session_dir / "video"
        audio_dir = session_dir / "audio"
        video_dir.mkdir(parents=True, exist_ok=True)

        resolution: PlaylistResolution | None = None
        if self.refresh_master_variants:
            hints = getattr(self, "master_upgrade_hints", None)
            if hints is None:
                hints = {}
                self.master_upgrade_hints = hints
            hint = hints.pop(stream_url, None)
            if hint is not None and time.monotonic() - hint[0] <= 30.0:
                resolution = hint[1]
        if resolution is None:
            resolution = await self._resolve_playlists(stream_url)
        variants: list[dict] = list(resolution.variants)
        video_playlist_url = resolution.video_url
        audio_playlist_url = resolution.audio_url
        playlist_secret = resolution.mouflon_secret
        session_name = Path(session_dir).name
        outcomes = getattr(self, "record_outcomes", None)
        if outcomes is None:
            outcomes = {}
            self.record_outcomes = outcomes
        outcomes.pop(session_name, None)
        self.media_urls[session_name] = (video_playlist_url, audio_playlist_url)
        secrets = getattr(self, "media_secrets", None)
        if secrets is None:
            secrets = {}
            self.media_secrets = secrets
        if playlist_secret:
            secrets[session_name] = playlist_secret
        else:
            secrets.pop(session_name, None)
        resolved_ok = resolution.ok
        if not resolved_ok and not variants:
            master_missing = resolution.http_status in (404, 410)
            if master_missing:
                # Un 404/410 de la lista maestra no es un enlace de un solo uso caducado:
                # suele ser una emisión terminada/privada o un CDN que ya no la sirve.
                # El motor aplica un backoff creciente para no crear una sesión cada 5 s.
                outcomes[session_name] = "master_not_found"
                print(i18n.tr("[i] {session}: la lista de emisión no está disponible "
                              "(HTTP {status}); se reintentará más tarde",
                              session=session_name, status=resolution.http_status))
            else:
                if resolution.expired:
                    outcomes[session_name] = "link_expired"
                # El enlace ya no vale (token de un solo uso o caducado): no insistir con la
                # misma URL. El motor dará un respiro al modelo y lo reintentará más tarde.
                print(i18n.tr("[!] {session}: no se pudo leer la lista de emisión; se reintentará más tarde",
                              session=session_name))
            return session_dir
        quality_setting = recording_quality(self.settings)
        logged_below_master: set[str] = set()

        def _log_below_master(active: dict | None) -> None:
            if not active or not variants:
                return
            ordered = self._quality_order(variants, quality_setting)
            top = ordered[0] if ordered else None
            if not top or not self._variant_is_better(top, active, quality_setting):
                return
            top_height = top.get("height")
            active_height = active.get("height")
            if not top_height or not active_height:
                return
            active_key = str(active.get("url") or "")
            if active_key in logged_below_master:
                return
            logged_below_master.add(active_key)
            print(i18n.tr("[i] {session}: master solo lista {master}p; grabando {active}p; se reintentara el refresco",
                          session=session_name, master=top_height, active=active_height))

        if variants:
            self.media_variants[session_name] = variants
            best = next((v for v in variants if v["url"] == video_playlist_url), variants[0])
            quality = (f'{best["width"]}x{best["height"]}' if best.get("height")
                       else f'{best["bandwidth"] // 1000} kbps')
            print(i18n.tr("[i] {session}: calidad elegida {quality} (de {n} variantes)",
                          session=session_name, quality=quality, n=len(variants)))
            _log_below_master(best)
        grace_period = float(self.settings.get("grace_period_seconds", 40))
        poll_interval = float(self.settings.get("segment_poll_seconds", 2.0))

        # Variantes a probar, en orden: la elegida y luego las demás. Si la primera no da ni un
        # segmento (403, CDN caído...), se prueba la siguiente en la misma sesión y se avisa.
        attempts: list[dict] = []
        chosen = next((v for v in variants if v["url"] == video_playlist_url), None)
        for v in [chosen or {"url": video_playlist_url},
                  *self._quality_order(variants, quality_setting)]:
            if v["url"] not in {a["url"] for a in attempts}:
                attempts.append(v)
        attempts = attempts[:3]

        video_task: asyncio.Task | None = None
        audio_task: asyncio.Task | None = None
        link_expired = False
        selected_variant: dict | None = None
        selected_audio_url: str | None = None

        def _has_media_files(directory: Path) -> bool:
            try:
                for entry in directory.iterdir():
                    if not entry.is_file() or "_init." in entry.name:
                        continue
                    if entry.suffix.lower() in (".ts", ".mp4", ".m4s"):
                        return True
            except OSError:
                pass
            return False

        async def _clean_audio() -> None:
            if audio_dir.exists():
                for p in list(audio_dir.iterdir()):
                    if p.is_file():
                        try:
                            await asyncio.to_thread(p.unlink, missing_ok=True)
                        except OSError:
                            pass

        def _clear_audio() -> None:
            if audio_dir.exists():
                for p in list(audio_dir.iterdir()):
                    if p.is_file():
                        try:
                            p.unlink(missing_ok=True)
                        except OSError:
                            pass

        upgrade_event = asyncio.Event()
        upgrade_result: dict = {}
        active_variant: dict = {"v": attempts[0] if attempts else None}
        refresh_stop = asyncio.Event()
        refresh_task: asyncio.Task | None = None

        async def _master_refresh_loop() -> None:
            loop = asyncio.get_running_loop()
            started = loop.time()
            delay = max(0.01, float(getattr(self, "master_refresh_first_delay", 3.0)))
            fast = max(0.01, float(getattr(self, "master_refresh_fast_interval", 10.0)))
            slow = max(fast, float(getattr(self, "master_refresh_slow_interval", 120.0)))
            window = max(0.0, float(getattr(self, "master_upgrade_window", 25.0)))
            while not refresh_stop.is_set():
                try:
                    await asyncio.wait_for(refresh_stop.wait(), timeout=delay)
                    return
                except asyncio.TimeoutError:
                    pass
                res = await self._resolve_playlists(stream_url)
                if refresh_stop.is_set():
                    return
                if not res.ok or not res.variants:
                    delay = fast if (loop.time() - started) < window else slow
                    continue
                self.media_variants[session_name] = list(res.variants)
                ordered = self._quality_order(res.variants, quality_setting)
                best = ordered[0] if ordered else None
                current = active_variant.get("v") or {}
                if self._variant_is_better(best, current, quality_setting):
                    new_audio = best.get("audio_url") if best else None
                    self.media_urls[session_name] = (best["url"], new_audio)
                    upgrade_result["resolution"] = res
                    upgrade_result["variant"] = best
                    upgrade_event.set()
                    return
                self.media_urls[session_name] = (res.video_url, res.audio_url)
                delay = fast if (loop.time() - started) < window else slow

        initial_best = self._quality_order(variants, quality_setting)
        initial_height = initial_best[0].get("height") if initial_best else None
        # Solo merece la pena refrescar si el arranque no ha encontrado ya una calidad alta;
        # así no se multiplican peticiones al master en grabaciones que ya van en 960p+.
        should_refresh = (
            self.refresh_master_variants
            and bool(attempts)
            and (not variants or not initial_height or initial_height <= 720)
        )
        upgraded_session = False
        try:
            if should_refresh:
                refresh_task = asyncio.create_task(_master_refresh_loop())
            for i, variant in enumerate(attempts):
                active_variant["v"] = variant
                expected = ((variant["width"], variant["height"])
                            if variant.get("width") and variant.get("height") else None)
                variant_audio_url = (
                    variant.get("audio_url") if "audio_url" in variant else audio_playlist_url
                )
                poll_outcome: dict = {}
                audio_outcome: dict = {}
                video_task = asyncio.create_task(
                    self._poll_playlist(
                        playlist_url=variant["url"],
                        target_dir=video_dir,
                        grace_period=grace_period,
                        poll_interval=poll_interval,
                        stop_event=stop_event,
                        expected_resolution=expected,
                        outcome=poll_outcome,
                        mouflon_secret=playlist_secret,
                    )
                )
                audio_task = None
                if variant_audio_url:
                    audio_task = asyncio.create_task(
                        self._poll_playlist(
                            playlist_url=variant_audio_url,
                            target_dir=audio_dir,
                            grace_period=grace_period,
                            poll_interval=poll_interval,
                            stop_event=stop_event,
                            outcome=audio_outcome,
                            mouflon_secret=playlist_secret,
                        )
                    )

                segs = 0
                audio_ended_early = False
                upgraded = False
                upgrade_wait = asyncio.create_task(upgrade_event.wait()) if refresh_task else None
                try:
                    while True:
                        wait_for_tasks = {video_task}
                        if audio_task is not None:
                            wait_for_tasks.add(audio_task)
                        if upgrade_wait is not None:
                            wait_for_tasks.add(upgrade_wait)
                        done, _ = await asyncio.wait(wait_for_tasks, return_when=asyncio.FIRST_COMPLETED)
                        if upgrade_wait is not None and upgrade_wait in done:
                            upgraded = True
                            break
                        if video_task in done:
                            segs = video_task.result()
                            break
                        if audio_task is not None and audio_task in done:
                            audio_task.result()  # consume resultado/errores
                            if stop_event is not None and stop_event.is_set():
                                video_task.cancel()
                                await asyncio.gather(video_task, return_exceptions=True)
                                video_task = None
                                break
                            audio_ended_early = True
                            video_task.cancel()
                            await asyncio.gather(video_task, return_exceptions=True)
                            video_task = None
                            break
                finally:
                    if upgrade_wait is not None and not upgrade_wait.done():
                        upgrade_wait.cancel()
                        await asyncio.gather(upgrade_wait, return_exceptions=True)

                if upgraded:
                    upgraded_session = True
                    for t in (video_task, audio_task):
                        if t is not None and not t.done():
                            t.cancel()
                    pending = [t for t in (video_task, audio_task) if t is not None]
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                    video_task = None
                    audio_task = None
                    break

                if audio_ended_early:
                    # El audio terminó antes que el vídeo: se corta la sesión para renovar
                    # ambos enlaces; se conserva solo si ya había vídeo real.
                    if _has_media_files(video_dir):
                        selected_variant = variant
                        selected_audio_url = None
                        if audio_outcome.get("expired"):
                            link_expired = False
                        break
                    _clear_audio()
                    audio_task = None
                    if audio_outcome.get("expired") or poll_outcome.get("expired"):
                        link_expired = True
                        break
                    for f in video_dir.glob("000000_init*"):
                        f.unlink(missing_ok=True)
                    if i + 1 < len(attempts):
                        nxt = attempts[i + 1]
                        nxt_q = (f'{nxt["width"]}x{nxt["height"]}' if nxt.get("height")
                                 else f'{nxt.get("bandwidth", 0) // 1000} kbps')
                        print(i18n.tr("[!] {session}: esa variante no dio segmentos; se prueba {quality}",
                                      session=session_name, quality=nxt_q))
                    continue

                if segs or (stop_event is not None and stop_event.is_set()):
                    if segs:
                        selected_variant = variant
                        selected_audio_url = variant_audio_url
                    if audio_task is not None and audio_task.done():
                        audio_task.result()
                    break

                # Nada grabado: se para el audio de esta variante y se limpia antes de probar otra
                if audio_task is not None:
                    if not audio_task.done():
                        audio_task.cancel()
                    await asyncio.gather(audio_task, return_exceptions=True)
                    audio_task = None
                await _clean_audio()
                if poll_outcome.get("expired") or audio_outcome.get("expired"):
                    link_expired = True
                    break
                for f in video_dir.glob("000000_init*"):
                    f.unlink(missing_ok=True)
                if i + 1 < len(attempts):
                    nxt = attempts[i + 1]
                    nxt_q = (f'{nxt["width"]}x{nxt["height"]}' if nxt.get("height")
                             else f'{nxt.get("bandwidth", 0) // 1000} kbps')
                    print(i18n.tr("[!] {session}: esa variante no dio segmentos; se prueba {quality}",
                                  session=session_name, quality=nxt_q))

            if upgraded_session:
                selected_variant = None
                if "resolution" in upgrade_result:
                    hints = getattr(self, "master_upgrade_hints", None)
                    if hints is None:
                        hints = {}
                        self.master_upgrade_hints = hints
                    hints[stream_url] = (time.monotonic(), upgrade_result["resolution"])
                outcomes[session_name] = "variant_upgraded"
                print(i18n.tr("[i] {session}: hay una calidad mejor disponible; se reinicia la captura para grabarla",
                              session=session_name))
            if selected_variant is not None:
                self.media_urls[session_name] = (selected_variant["url"], selected_audio_url)
                _log_below_master(selected_variant)
            if audio_task is not None and not audio_task.done():
                # La lista de vídeo se cerró antes que la de audio (token caducado, fin de
                # emisión): no esperar el periodo de gracia entero del audio.
                done, _pending = await asyncio.wait({audio_task}, timeout=5.0)
                if not done:
                    audio_task.cancel()
                await asyncio.gather(audio_task, return_exceptions=True)
        finally:
            refresh_stop.set()
            if refresh_task is not None and not refresh_task.done():
                refresh_task.cancel()
            children = [t for t in (video_task, audio_task, refresh_task) if t is not None]
            for t in children:
                if not t.done():
                    t.cancel()
            if children:
                await asyncio.gather(*children, return_exceptions=True)

        if link_expired:
            outcomes[session_name] = "link_expired"
        # Si no se descargó ningún fragmento en audio/, elimina la carpeta vacía
        if audio_dir.exists() and not any(audio_dir.iterdir()):
            audio_dir.rmdir()

        return session_dir
