from abc import ABC, abstractmethod
import asyncio
import base64
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse
import zlib

import aiohttp

try:
    # Cliente con la huella TLS/HTTP2 de Chrome. Algunos CDN (Chaturbate) responden
    # «403 w3: Forbidden» a cualquier cliente "de script", aunque las cabeceras sean las mismas.
    from curl_cffi.requests import AsyncSession as BrowserSession
except ImportError:  # sin el paquete se sigue usando aiohttp (con los CDN que no filtran)
    BrowserSession = None

from core.fmp4_fix import init_resolution

# Claves conocidas de Mouflon (extraídas de bundle de producción de Stripchat)
KNOWN_MOUFLON_KEYS: dict[str, str] = {
    "NTK9aqcLmNFMWrpQ": "tOcYOap4Ty1l9Jzb",
    "test": "secret",
}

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
    """Espaciado mínimo entre peticiones a un mismo host (compartido por toda la app)."""

    _state: dict[str, tuple[asyncio.Lock, list[float]]] = {}

    @classmethod
    async def wait(cls, host: str, min_interval: float) -> None:
        lock, last = cls._state.setdefault(host, (asyncio.Lock(), [0.0]))
        async with lock:
            loop = asyncio.get_running_loop()
            delay = last[0] + min_interval - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            last[0] = loop.time()


class RateLimited(Exception):
    """La plataforma sigue bloqueando por exceso de peticiones tras varios reintentos."""


class BasePlatform(ABC):
    name: str = "Base"
    api_min_interval: float = 0.0  # segundos mínimos entre consultas a la API de la plataforma
    # ¿Las listas y segmentos solo se pueden pedir con la huella TLS de un navegador?
    media_needs_browser_tls: bool = False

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
        # la última resolución de lista maestra salió bien (para no reintentar un enlace muerto)
        self.last_resolve_ok: bool = True

    async def _api_get_json(self, url: str, headers: dict | None = None, retries: int = 3):
        """GET de una API con espaciado por host y reintentos ante 429 (demasiadas peticiones).
        Devuelve (status, json|None). Lanza RateLimited si sigue bloqueando o si la respuesta
        llega corrupta (el WAF de la plataforma a veces devuelve una página mal comprimida)."""
        host = urlparse(url).netloc
        backoff = 3.0
        for attempt in range(retries + 1):
            if self.api_min_interval > 0:
                await _HostThrottle.wait(host, self.api_min_interval)
            try:
                async with self.session.get(url, headers=headers or self.headers, timeout=15) as resp:
                    if resp.status == 429:
                        if attempt < retries:
                            await asyncio.sleep(backoff)
                            backoff *= 2
                            continue
                        raise RateLimited(f"{self.name} bloquea por exceso de peticiones (429)")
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
            except zlib.error as exc:
                # Respuesta con la codificación mal puesta: se trata como bloqueo y se descansa
                raise RateLimited(f"{self.name} devolvió una respuesta ilegible ({exc})") from exc
        return 429, None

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
            resp = await browser.get(url, headers=headers or self.headers, timeout=timeout)
            return (
                int(resp.status_code),
                str(resp.headers.get("content-type") or ""),
                bytes(resp.content),
            )
        except Exception:
            return None

    async def _media_fetch(self, url: str, headers: dict | None = None, timeout: int = 20):
        """GET de una lista o un segmento. Devuelve (status, content_type, bytes).

        Con `media_needs_browser_tls` se hace con la huella de un navegador; si no, con la
        sesión aiohttp compartida. Los errores de red se devuelven como status 0.
        """
        headers = headers or self.headers
        browser = self._browser()
        if browser is not None:
            try:
                resp = await browser.get(url, headers=headers, timeout=timeout)
            except Exception as exc:
                self._warn_media_error(exc)
                return 0, "", b""
            content_type = str(resp.headers.get("content-type") or "")
            return resp.status_code, content_type, bytes(resp.content)
        try:
            async with self.session.get(url, headers=headers, timeout=timeout) as resp:
                return resp.status, str(resp.content_type or ""), await resp.read()
        except Exception as exc:
            self._warn_media_error(exc)
            return 0, "", b""

    def _warn_media_error(self, exc: Exception) -> None:
        """Explica un «HTTP 0» una vez cada minuto por plataforma (antes se perdía el motivo)."""
        now = time.time()
        if now - getattr(self, "_last_media_warn", 0.0) < 60:
            return
        self._last_media_warn = now
        print(f"[!] {self.name}: error de red al pedir medios ({type(exc).__name__}: {str(exc)[:160]})")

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
        pattern = re.compile(r'_([^_]+)_(\d+(?:_part\d+)?)\.mp4(?:[?#].*)?$')
        m = pattern.search(url)
        if not m:
            return url
        obf_token = m.group(1)
        timestamp_or_part = m.group(2)

        rev = obf_token[::-1]
        missing_padding = len(rev) % 4
        if missing_padding:
            rev += "=" * (4 - missing_padding)

        try:
            raw_bytes = base64.b64decode(rev)
            key_hash = hashlib.sha256(secret.encode("utf-8")).digest()
            dec_bytes = bytes([b ^ key_hash[i % len(key_hash)] for i, b in enumerate(raw_bytes)])
            decrypted_token = dec_bytes.decode("utf-8")
            new_tail = f"_{decrypted_token}_{timestamp_or_part}.mp4"
            return pattern.sub(new_tail, url)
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
        self, master_url: str, text: str | None = None, out_variants: list | None = None
    ) -> tuple[str, str | None]:
        """Resuelve la variante de vídeo de mayor resolución (el bitrate desempata) y, si existe,
        su playlist de audio.

        Valida que sea una lista HLS válida (#EXTM3U) y gestiona esquemas anti-adblock como Mouflon.
        Si ya se descargó la lista (`text`), no se vuelve a pedir: hay plataformas (Chaturbate)
        que dan enlaces de un solo uso y la segunda petición devolvería 403.

        Las variantes se devuelven en `out_variants` cuando se pasa una lista: el conector es
        compartido por todas las grabaciones de la plataforma, así que `last_master_variants`
        puede haberlo cambiado otra sesión mientras esta esperaba a la red.
        """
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
                if status != 200:
                    print(f"[!] Error HTTP {status} al solicitar master playlist: {master_url}")
                    return (master_url, None)
                text = body.decode("utf-8", "replace")
            except Exception as exc:
                print(f"[!] Excepción de red al resolver master playlist: {exc}")
                return (master_url, None)

        if not text or "#EXTM3U" not in text:
            print(f"[!] Respuesta no válida como HLS (#EXTM3U ausente): {master_url}")
            return (master_url, None)
        self.last_resolve_ok = True

        # Detectar tokens Mouflon PSCH en master playlist
        mouflon_schemes = re.findall(r"^#EXT-X-MOUFLON:PSCH:([^:\r\n]+):([^\r\n]+)", text, re.MULTILINE)
        matched_scheme = None
        matched_key = None
        for scheme_ver, key_id in mouflon_schemes:
            if key_id in KNOWN_MOUFLON_KEYS:
                matched_scheme = scheme_ver
                matched_key = key_id
                self._mouflon_secret = KNOWN_MOUFLON_KEYS[key_id]
                break

        if not matched_key and mouflon_schemes:
            # Fallback a la primera clave conocida si ninguna coincidió exactamente
            matched_scheme = mouflon_schemes[0][0]
            matched_key = "NTK9aqcLmNFMWrpQ"
            self._mouflon_secret = KNOWN_MOUFLON_KEYS.get(matched_key)

        if "#EXT-X-STREAM-INF" not in text:
            # No es multivariante, devolver la URL original con tokens si aplica
            final_url = master_url
            if matched_scheme and matched_key:
                p = urlparse(final_url)
                qs = parse_qs(p.query)
                qs["psch"] = [matched_scheme]
                qs["pkey"] = [matched_key]
                final_url = urlunparse(p._replace(query=urlencode(qs, doseq=True)))
            return (final_url, None)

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

        self.last_master_variants = variants
        if out_variants is not None:
            out_variants.extend(variants)
        ordered = self._quality_order(variants, recording_quality(self.settings))
        best = ordered[0] if ordered else {"url": master_url, "audio_group": None}
        best_video_url = best["url"]
        best_audio_group = best.get("audio_group")

        audio_url: str | None = None
        if best_audio_group and best_audio_group in audio_groups:
            candidates = audio_groups[best_audio_group]
            default_matches = [url for is_def, url in candidates if is_def]
            audio_url = default_matches[0] if default_matches else candidates[0][1]

        return (best_video_url, audio_url)

    def live_rewrite(self, text: str, playlist_url: str) -> str | None:
        """Convierte una media playlist en una que un reproductor externo (mpv) puede seguir:
        segmentos con su dirección real (Mouflon descifrado) y rutas absolutas. None si es el
        anuncio previo o no es una lista válida."""
        if not text or "#EXTM3U" not in text or "#EXT-X-MOUFLON-ADVERT" in text:
            return None
        skip = ("#EXT-X-MOUFLON", "#EXT-X-PART", "#EXT-X-PRELOAD-HINT", "#EXT-X-SERVER-CONTROL",
                "#EXT-X-RENDITION-REPORT", "#EXT-X-SKIP", "#EXT-X-PART-INF")
        out: list[str] = []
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
            if self._mouflon_secret and ".mp4" in uri:
                uri = self._decrypt_mouflon_v2_url(uri, self._mouflon_secret)
            out.append(urljoin(playlist_url, uri))
            segments += 1
        return "\n".join(out) + "\n" if segments else None

    async def live_playlist_url(self, stream_url: str) -> str | None:
        """Variante concreta (con los parámetros anti-anuncios) para verla en directo, o None si
        la plataforma no la necesita y el reproductor puede abrir la dirección tal cual."""
        return None

    async def _download_bytes(self, url: str, dest_file: Path) -> bool:
        """Descarga un fragmento multimedia verificando que no sea HTML ni respuesta errónea."""
        parsed = urlparse(url)
        headers = {
            **self.headers,
            "Referer": f"{parsed.scheme}://{parsed.netloc}/",
            "Origin": f"{parsed.scheme}://{parsed.netloc}",
        }

        try:
            status, content_type, data = await self._media_fetch(url, headers, timeout=20)
            if status != 200:
                return False
            content_type = content_type.lower()
            if "html" in content_type or "text" in content_type:
                return False

            if not data or len(data) < 100:
                return False

            # Descartar respuestas de error HTML disfrazadas
            head_sample = data[:64].lower()
            if b"<!doctype" in head_sample or b"<html" in head_sample or b"<error" in head_sample:
                return False
            # Una playlist (p. ej. el anuncio previo de Stripchat) no es vídeo
            if data.lstrip()[:7] == b"#EXTM3U":
                return False

            # Verificación de integridad elemental para contenedores multimedia
            dest_suffix = dest_file.suffix.lower()
            if dest_suffix == ".ts":
                # MPEG-TS: paquetes de 188 bytes que empiezan por el byte de sincronización 0x47
                sync = data.find(b"G")
                if sync < 0 or sync >= 188 or (len(data) > sync + 188 and data[sync + 188] != 0x47):
                    return False
            elif dest_suffix in (".mp4", ".m4s"):
                # fMP4 debe contener cajas reconocidas (ftyp, moof, sidx, styp, free)
                atom_type = data[4:8]
                if atom_type not in (b"ftyp", b"moof", b"sidx", b"styp", b"free", b"skip"):
                    return False

            # En otro hilo: con muchas grabaciones a la vez, escribir aquí paraba el motor segundos
            await asyncio.to_thread(dest_file.write_bytes, data)
            return True
        except Exception:
            return False

    async def _poll_playlist(
        self,
        playlist_url: str,
        target_dir: Path,
        grace_period: float,
        poll_interval: float,
        stop_event: asyncio.Event | None = None,
        expected_resolution: tuple[int, int] | None = None,
    ) -> int:
        """Descarga los segmentos de una lista. Devuelve cuántos segmentos reales bajó.

        Si la lista no responde varias veces seguidas (403, 404, caída del CDN), termina
        enseguida en vez de esperar el periodo de gracia entero: el llamador puede probar
        otra variante. Con `expected_resolution` avisa si la emisión real va a otra resolución."""
        target_dir.mkdir(parents=True, exist_ok=True)
        seen_segments: set[str] = set()
        init_downloaded = False
        segment_counter = 0
        real_segments_count = 0
        http_errors = 0
        last_new_segment_time = asyncio.get_running_loop().time()

        parsed_pl = urlparse(playlist_url)
        headers = {
            **self.headers,
            "Referer": f"{parsed_pl.scheme}://{parsed_pl.netloc}/",
            "Origin": f"{parsed_pl.scheme}://{parsed_pl.netloc}",
        }

        while True:
            if stop_event and stop_event.is_set():
                break

            now = asyncio.get_running_loop().time()
            if (now - last_new_segment_time) > grace_period:
                break

            try:
                status, _, body = await self._media_fetch(playlist_url, headers, timeout=15)
                if status != 200:
                    http_errors += 1
                    if http_errors >= 5 and real_segments_count == 0:
                        print(f"[!] La lista responde HTTP {status}: se deja de intentar ({playlist_url[:90]})")
                        break
                    await asyncio.sleep(poll_interval)
                    continue
                playlist_text = body.decode("utf-8", "replace")
                http_errors = 0
            except Exception:
                http_errors += 1
                if http_errors >= 5 and real_segments_count == 0:
                    break
                await asyncio.sleep(poll_interval)
                continue

            if not playlist_text or "#EXTM3U" not in playlist_text:
                await asyncio.sleep(poll_interval)
                continue

            # Si nos dan una master playlist (lista de calidades), pasar a la mejor variante
            if "#EXT-X-STREAM-INF" in playlist_text:
                resolved, _ = await self._resolve_playlists(playlist_url, playlist_text)
                if resolved and resolved != playlist_url:
                    playlist_url = resolved
                await asyncio.sleep(poll_interval)
                continue

            # Si devuelve anuncio pre-roll (#EXT-X-MOUFLON-ADVERT), esperar a que pase al directo real
            if "#EXT-X-MOUFLON-ADVERT" in playlist_text:
                await asyncio.sleep(poll_interval)
                continue

            lines = [line.strip() for line in playlist_text.splitlines() if line.strip()]
            new_in_this_tick = False

            # 1. Init segment (#EXT-X-MAP)
            for line in lines:
                if line.startswith("#EXT-X-MAP:") and not init_downloaded:
                    init_uri = self._extract_attr(line, "URI")
                    if init_uri:
                        init_url = urljoin(playlist_url, init_uri)
                        low = init_url.lower()
                        # Chaturbate LL-HLS usa init_*.m4s; Stripchat init*.mp4
                        ext = ".mp4" if (".mp4" in low or ".m4s" in low or "fmp4" in low) else ".ts"
                        init_dest = target_dir / f"000000_init{ext}"
                        if await self._download_bytes(init_url, init_dest):
                            init_downloaded = True
                            # Nota: no reiniciamos el grace period aquí para no enmascarar sesiones sin segmentos reales
                            if expected_resolution:
                                try:
                                    real = init_resolution(init_dest.read_bytes())
                                except OSError:
                                    real = None
                                if real and tuple(real) != tuple(expected_resolution):
                                    print(
                                        f"[!] La lista anuncia {expected_resolution[0]}x{expected_resolution[1]}"
                                        f" pero la emisión real es {real[0]}x{real[1]}: se graba la calidad real"
                                    )
                            break

            # 2. Segmentos multimedia reales
            candidate_uris: list[str] = []
            has_mouflon_uris = any(l.startswith("#EXT-X-MOUFLON:URI:") for l in lines)

            if has_mouflon_uris:
                for line in lines:
                    if line.startswith("#EXT-X-MOUFLON:URI:"):
                        cand = line.replace("#EXT-X-MOUFLON:URI:", "").strip()
                        if cand and not cand.endswith("media.mp4"):
                            candidate_uris.append(cand)
            else:
                for line in lines:
                    if not line.startswith("#"):
                        cand = line.strip()
                        # ignorar sub-playlists (.m3u8) y el placeholder media.mp4
                        if cand and not cand.endswith("media.mp4") and ".m3u8" not in cand.lower():
                            candidate_uris.append(cand)

            for cand in candidate_uris:
                # Desencriptar URI si aplica
                processed_uri = cand
                if self._mouflon_secret and ".mp4" in cand:
                    processed_uri = self._decrypt_mouflon_v2_url(cand, self._mouflon_secret)

                seg_url = urljoin(playlist_url, processed_uri)
                if seg_url not in seen_segments:
                    ext = ".mp4" if ".mp4" in seg_url.lower() or ".m4s" in seg_url.lower() else ".ts"
                    segment_counter += 1
                    seg_dest = target_dir / f"{segment_counter:06d}{ext}"
                    if await self._download_bytes(seg_url, seg_dest):
                        seen_segments.add(seg_url)
                        real_segments_count += 1
                        new_in_this_tick = True

            if new_in_this_tick:
                last_new_segment_time = asyncio.get_running_loop().time()

            await asyncio.sleep(poll_interval)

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

        variants: list[dict] = []
        video_playlist_url, audio_playlist_url = await self._resolve_playlists(
            stream_url, out_variants=variants
        )
        session_name = Path(session_dir).name
        self.media_urls[session_name] = (video_playlist_url, audio_playlist_url)
        if not self.last_resolve_ok and not variants:
            # El enlace ya no vale (token de un solo uso o caducado): no insistir con la misma
            # URL. El motor dará un respiro al modelo y lo reintentará más tarde.
            print(f"[!] {session_name}: no se pudo leer la lista de emisión; se reintentará más tarde")
            return session_dir
        quality_setting = recording_quality(self.settings)
        if variants:
            self.media_variants[session_name] = variants
            best = next((v for v in variants if v["url"] == video_playlist_url), variants[0])
            quality = (f'{best["width"]}x{best["height"]}' if best.get("height")
                       else f'{best["bandwidth"] // 1000} kbps')
            print(f"[i] {session_name}: calidad elegida {quality} (de {len(variants)} variantes)")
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

        audio_task: asyncio.Task | None = None
        if audio_playlist_url:
            audio_task = asyncio.create_task(
                self._poll_playlist(
                    playlist_url=audio_playlist_url,
                    target_dir=audio_dir,
                    grace_period=grace_period,
                    poll_interval=poll_interval,
                    stop_event=stop_event,
                )
            )

        video_task: asyncio.Task | None = None
        try:
            for i, variant in enumerate(attempts):
                expected = ((variant["width"], variant["height"])
                            if variant.get("width") and variant.get("height") else None)
                video_task = asyncio.create_task(
                    self._poll_playlist(
                        playlist_url=variant["url"],
                        target_dir=video_dir,
                        grace_period=grace_period,
                        poll_interval=poll_interval,
                        stop_event=stop_event,
                        expected_resolution=expected,
                    )
                )
                segs = await video_task
                if segs or (stop_event is not None and stop_event.is_set()):
                    break
                # Nada grabado: se quita el inicio de este intento antes de probar otra variante
                for f in video_dir.glob("000000_init*"):
                    f.unlink(missing_ok=True)
                if i + 1 < len(attempts):
                    nxt = attempts[i + 1]
                    nxt_q = (f'{nxt["width"]}x{nxt["height"]}' if nxt.get("height")
                             else f'{nxt.get("bandwidth", 0) // 1000} kbps')
                    print(f"[!] {session_name}: esa variante no dio segmentos; se prueba {nxt_q}")
            if audio_task:
                await asyncio.gather(audio_task, return_exceptions=True)
        finally:
            for t in (video_task, audio_task):
                if t and not t.done():
                    t.cancel()

        # Si no se descargó ningún fragmento en audio/, elimina la carpeta vacía
        if audio_dir.exists() and not any(audio_dir.iterdir()):
            audio_dir.rmdir()

        return session_dir
