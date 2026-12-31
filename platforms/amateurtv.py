# platforms/amateurtv.py
"""AmateurTV (amateur.tv).

El dominio antiguo amateurtv.com ya no responde (fallo SSL), así que se usa la API de la web
actual: /v3/readmodel/show/{usuario}/es devuelve el estado y, si está en directo y en público,
una playlist HLS con token dentro de `videoTechnologies`.

Las emisiones van cifradas con SAMPLE-AES, pero la clave está publicada junto a la lista: se
descarga y ffmpeg descifra al unir. Las salas `easystream` no publican HLS grabable y se capturan
por WebSocket (ver platforms/easystream.py); su dirección se representa con el esquema
`easystream://<sub>/<usuario>`.
"""
import asyncio
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit

import aiohttp

from platforms.base import BasePlatform, RateLimited, _HostThrottle
from platforms.easystream import (
    EasyStreamClient, EasyStreamError, format_signature, kid_from_init,
)
from core import i18n
from core.config_manager import ffmpeg_proxy_args
from core.fmp4_fix import has_video
from core.url_safety import (
    MAX_MANIFEST_BYTES, FetchedText, UnsafeRemoteUrl, is_hls_playlist,
    local_validated_playlist_url, loopback_bypass_proxy_env,
    read_limited_response, resolve_validated_hls_playlist, response_final_url,
    safe_aiohttp_get, safe_remote_url,
)

API_URL = "https://www.amateur.tv/v3/readmodel/show/{user}/es"
CACHE_URL = "https://www.amateur.tv/v3/readmodel/cache/show/{user}/es"
VIEWER_TOKEN_URL = "https://www.amateur.tv/v3/readmodel/easystream/viewer-token"
ORIGIN = "https://www.amateur.tv"
EASY_SCHEME = "easystream://"
ENCRYPTION_CACHE_TTL = 60.0
VIEWER_CACHE_TTL = 60.0
VIEWER_FIELDS = ("num_viewers", "viewers", "viewersCount", "viewerCount", "viewer_count")
def _retry_delay(idle_rounds: int) -> float:
    """Espera entre intentos de reconexión: 2 s si acaba de llegar algo, y sube si no llega nada."""
    return 2.0 if idle_rounds <= 0 else min(8.0, 2.0 ** idle_rounds)


def _easy_timeouts(stall_seconds: float) -> tuple[float, float]:
    """(setup_timeout, media_timeout) para que dos intentos sin medios no superen el vigilante.

    El vigilante de atascos cuenta desde el último fragmento escrito; con el presupuesto
    repartido entre conexión/preparación y espera de medios, incluso dos reintentos
    completos terminan antes de `stall_seconds` (con margen para los sleeps).
    """
    try:
        stall = float(stall_seconds or 0)
    except (TypeError, ValueError):
        stall = 90.0
    if stall > 0:
        budget = max(5.0, min(30.0, (stall - 8.0) / 2.8))
    else:
        budget = 30.0
    setup = max(2.0, budget * 0.35)
    media = max(3.0, budget - setup)
    return setup, media


def _audio_only_grace(stall_seconds: float) -> float:
    """Cuánto esperar a que vuelva el vídeo antes de reconectar (siempre bajo el vigilante)."""
    try:
        stall = float(stall_seconds or 0)
    except (TypeError, ValueError):
        stall = 90.0
    if stall <= 0:
        return 15.0
    return max(1.0, min(15.0, stall / 4.0))


def _write_parts_manifest(video: Path, parts: list[dict]) -> None:
    """Manifiesto de tramos cuando la emisión cambió de formato a mitad.

    Solo se escribe si hay más de un tramo: una grabación normal sigue teniendo únicamente
    `000000_init.mp4`, sin pasos nuevos que puedan fallar.
    """
    if len(parts) < 2:
        return
    tmp = video / ".parts.json.tmp"
    tmp.write_text(json.dumps({"parts": parts}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(video / "parts.json")


class AmateurTVPlatform(BasePlatform):
    name = "AmateurTV"
    api_min_interval = 0.4

    async def _get_json(self, url: str, headers: dict, browser_fallback: bool = True,
                        priority: int = 10) -> tuple[int | None, dict | None, Exception | None]:
        """GET JSON con aiohttp; ante 403/503 o error de red reintenta con huella de navegador.

        Respeta el espaciado por host y el enfriamiento compartido ante 429. Algunas redes
        rechazan clientes de script con 403; la sesión curl_cffi (la misma que se usa para
        Chaturbate) sí pasa.
        """
        host = urlsplit(url).netloc
        remaining = _HostThrottle.cooldown_remaining(host)
        if remaining > 0:
            raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                      platform=self.name), retry_after=remaining)
        if self.api_min_interval > 0:
            await _HostThrottle.wait(host, self.api_min_interval, priority=priority)
        remaining = _HostThrottle.cooldown_remaining(host)
        if remaining > 0:
            raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                      platform=self.name), retry_after=remaining)
        status: int | None = None
        data: dict | None = None
        error: Exception | None = None
        try:
            async with safe_aiohttp_get(
                self.session, url, validate=safe_remote_url, headers=headers, timeout=15,
            ) as resp:
                status = resp.status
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
                                              platform=self.name), retry_after=retry_after)
                if status == 200:
                    try:
                        parsed = await resp.json(content_type=None)
                        if isinstance(parsed, dict):
                            data = parsed
                    except Exception as exc:
                        error = exc
        except RateLimited:
            raise
        except UnsafeRemoteUrl as exc:
            return None, None, exc
        except Exception as exc:
            error = exc
        if data is not None:
            return status, data, None
        if browser_fallback and (status is None or status in (403, 503) or (status == 200 and error is not None)):
            fallback = await self._browser_fetch(url, headers=headers, timeout=15)
            if fallback is not None:
                b_status, _, raw = fallback
                status = b_status
                if b_status == 200:
                    try:
                        parsed = json.loads(raw.decode("utf-8", "replace"))
                        if isinstance(parsed, dict):
                            return 200, parsed, None
                    except Exception as exc:
                        error = exc
        return status, None, error

    @staticmethod
    def _error_text(error: Exception | None) -> str:
        if error is None:
            return i18n.tr("respuesta no válida")
        text = str(error).strip()
        return f"{type(error).__name__}: {text}" if text else type(error).__name__

    def _forget_viewers(self, key: str) -> None:
        self.viewer_counts.pop(key, None)
        cache = getattr(self, "_viewer_cache_at", None)
        if isinstance(cache, dict):
            cache.pop(key, None)

    async def get_stream_url(self, username: str) -> str | None:
        clean_user = username.strip().strip("/")
        headers = {
            **self.headers,
            "Accept": "application/json, */*",
            "Referer": f"https://www.amateur.tv/{clean_user}",
        }
        status, data, error = await self._get_json(API_URL.format(user=clean_user), headers)
        if status != 200 or not isinstance(data, dict):
            self._forget_viewers(clean_user.lower())
            self.unrecordable.pop(clean_user.lower(), None)
            if status is not None and status != 200 and status != 0:
                self._diag(clean_user, i18n.tr(
                    "[!] AmateurTV respondió HTTP {status} al comprobar {user}; no se puede saber si está en directo",
                    status=status, user=clean_user))
            else:
                self._diag(clean_user, i18n.tr(
                    "[!] No se pudo consultar AmateurTV para {user}: {error}",
                    user=clean_user, error=self._error_text(error)))
            return None

        if not isinstance(data, dict) or str(data.get("status", "")).lower() != "online":
            self._forget_viewers(clean_user.lower())
            self.unrecordable.pop(clean_user.lower(), None)
            self._diag(clean_user, "")
            return None
        key = clean_user.lower()
        if data.get("isPublic") is False:
            # En privado no hay emisión pública: se explica en la ficha en vez de parecer desconectada
            self._forget_viewers(key)
            self.unrecordable[key] = "En directo, pero está en privado: no hay emisión pública que grabar"
            self._diag(clean_user, "")
            return None

        # La ficha de la emisión a veces ya trae espectadores: si no, se pide a la API de
        # caché como mucho una vez por minuto (no en cada sondeo de cada modelo).
        if any(field in data for field in VIEWER_FIELDS):
            self._remember_viewers(clean_user, data)
        else:
            vcache = getattr(self, "_viewer_cache_at", None)
            if not isinstance(vcache, dict):
                vcache = {}
                self._viewer_cache_at = vcache
            now = time.monotonic()
            last_check = vcache.get(key)
            if last_check is None or now - float(last_check) >= VIEWER_CACHE_TTL:
                vcache[key] = now
                cache_status, cache_data, _cache_error = await self._get_json(
                    CACHE_URL.format(user=clean_user), headers,
                    browser_fallback=False, priority=0)
                if cache_status == 200 and isinstance(cache_data, dict):
                    self._remember_viewers(clean_user, cache_data)
                else:
                    self.viewer_counts.pop(key, None)
        sub = str((data.get("easystream") or {}).get("sub") or "").strip()
        if str(data.get("piece") or "").lower() == "easystream":
            if sub:
                # Su HLS no es grabable: la emisión real va por WebSocket
                self._diag(clean_user, "")
                return f"{EASY_SCHEME}{sub}/{clean_user}"
            self.unrecordable[key] = "En directo por EasyStream, pero la API no da el identificador de la emisión"
            return None

        techs = data.get("videoTechnologies") or {}
        candidates = []
        if isinstance(techs, dict):
            # Preferir las variantes HLS conocidas y luego cualquier .m3u8
            for name in ("fmp4-hls", "hls", "hlsV2"):
                val = techs.get(name)
                if isinstance(val, str):
                    candidates.append(val)
            candidates += [v for v in techs.values() if isinstance(v, str)]
        candidates += re.findall(r'https?://[^"\s]+?\.m3u8[^"\s]*', str(data))

        seen: set[str] = set()
        encrypted = False
        unreachable = False
        # Se prueban todas las variantes: alguna puede ir sin cifrar aunque otra lo esté
        for url in candidates:
            if ".m3u8" not in url or "dummy" in url or url in seen:
                continue
            seen.add(url)
            state = await self._is_encrypted(url)
            if state is None:
                unreachable = True
                continue
            if state:
                encrypted = True
                continue
            self.unrecordable.pop(key, None)
            self._diag(clean_user, "")
            return url
        self._forget_viewers(key)
        if encrypted:
            # Todas las variantes llevan cifrado sin clave pública: no se graba
            self.unrecordable[key] = "En directo, pero AmateurTV cifra la emisión sin clave pública: no se puede grabar"
        elif unreachable:
            self.unrecordable[key] = "En directo, pero no se pudo leer la lista de emisión de AmateurTV (red o bloqueo)"
        else:
            self.unrecordable[key] = "En directo, pero AmateurTV no publicó un enlace de emisión grabable"
        return None

    def _diag(self, username: str, message: str) -> None:
        """Anota en el log, una sola vez por cambio, por qué no se pudo comprobar la sala."""
        if not hasattr(self, "_diag_state"):
            self._diag_state: dict[str, str] = {}
        key = username.lower()
        if self._diag_state.get(key) == message:
            return
        if message:
            self._diag_state[key] = message
            print(message)
        else:
            self._diag_state.pop(key, None)

    async def record_stream(self, stream_url: str, session_dir: Path,
                            stop_event: asyncio.Event | None = None) -> Path:
        if stream_url.startswith(EASY_SCHEME):
            rest = stream_url[len(EASY_SCHEME):]
            sub, _, username = rest.partition("/")
            await self._record_easy(sub, username, session_dir, stop_event)
        else:
            await self._record_hls(stream_url, session_dir, stop_event)
        return session_dir

    async def _record_hls(self, stream_url: str, session_dir: Path,
                          stop_event: asyncio.Event | None) -> None:
        """Captura HLS con ffmpeg en trozos de MPEG-TS.

        La lista de AmateurTV apunta a un único fMP4 en directo que no termina nunca, así que
        descargar segmentos no sirve. ffmpeg lee la lista, descarga la clave SAMPLE-AES y
        descifra sobre la marcha; -f segment parte la salida para poder unirla después.

        Antes de arrancar ffmpeg se lee la lista y se validan sus URLs embebidas (segmentos,
        clave, mapa). ffmpeg recibe solo la lista local con URI `/media/...` de loopback y
        Python descarga cada medio validando cada salto de redirección (W-02): la whitelist
        y `-max_redirects 0` son defensa en profundidad, no la única barrera.
        """
        try:
            text = await self._fetch_text(stream_url)
        except RateLimited:
            return
        if text is None:
            print(i18n.tr("[!] {name}: no se pudo leer la lista HLS para validarla; no se graba",
                          name=self.name))
            return
        if not is_hls_playlist(text):
            print(i18n.tr("[!] {name}: la lista no es HLS válida o es un manifiesto DASH; no se graba",
                          name=self.name))
            return
        base_url = getattr(text, "final_url", None) or stream_url
        try:
            playlists = await resolve_validated_hls_playlist(
                text, base_url,
                fetch_text=self._fetch_text,
                validate=safe_remote_url,
            )
        except ValueError:
            # `rewrite_hls_playlist_urls` puede rechazar atributos HLS inválidos con
            # ValueError: se trata como la lista rechazada, sin excepción sin capturar.
            playlists = None
        if playlists is None:
            print(i18n.tr("[!] {name}: lista HLS con destino no permitido; no se graba",
                          name=self.name))
            return
        video = session_dir / "video"
        video.mkdir(parents=True, exist_ok=True)
        headers = "".join(f"{k}: {v}\r\n" for k, v in self.headers.items())
        ffmpeg = str(self.settings.get("ffmpeg_path") or "ffmpeg")
        # ffmpeg lee una copia local (loopback) de la lista ya validada y todas sus URI
        # (segmentos, claves, mapas) son rutas `/media/<id>` de ese mismo servidor: Python
        # descarga cada medio validando cada salto de redirección (W-02), así ffmpeg no
        # vuelve a pedir la URL remota ni puede seguir un 302 hacia una IP privada.
        proxy = str((self.settings or {}).get("proxy_url") or "").strip() or None
        with local_validated_playlist_url(
            playlists, validate=safe_remote_url, headers=dict(self.headers), proxy=proxy,
        ) as local_url:
            cmd = [
                ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
                # La lista y los medios se sirven en loopback; -max_redirects 0 y la
                # whitelist quedan como defensa en profundidad.
                "-protocol_whitelist", "http,https,tcp,tls,crypto",
                "-max_redirects", "0",
                "-rw_timeout", "30000000", "-user_agent", self.headers.get("User-Agent", ""),
                "-headers", headers, *ffmpeg_proxy_args(self.settings), "-i", local_url,
                "-map", "0:v?", "-map", "0:a?", "-dn", "-c", "copy",
                "-f", "segment", "-segment_time", "2", "-segment_format", "mpegts",
                "-reset_timestamps", "1", "-segment_start_number", "1",
                str(video / "%06d.ts"),
            ]
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                env=loopback_bypass_proxy_env(),
            )
            try:
                while proc.returncode is None:
                    if stop_event is not None and stop_event.is_set():
                        break
                    await asyncio.sleep(0.5)
            finally:
                if proc.returncode is None:
                    proc.terminate()
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=10)
                    except asyncio.TimeoutError:
                        proc.kill()
                        await proc.wait()

    async def _viewer_ref(self, username: str) -> tuple[str, str]:
        """(url del borde, token de espectador) para abrir el WebSocket de una sala."""
        headers = {
            **self.headers,
            "Accept": "application/json",
            "Referer": f"https://www.amateur.tv/{username}",
            "Origin": ORIGIN,
        }
        status, data, error = await self._get_json(VIEWER_TOKEN_URL, headers)
        if status != 200 or not isinstance(data, dict):
            detail = f"HTTP {status}" if status not in (None, 0, 200) else self._error_text(error)
            raise EasyStreamError(i18n.tr("viewer-token devolvió {detail}", detail=detail))
        body = data.get("body") if isinstance(data.get("body"), dict) else {}
        token = str(body.get("token") or "").strip()
        raw_edges = body.get("edges")
        if not isinstance(raw_edges, list):
            raw_edges = []
        edges = [e for e in raw_edges if isinstance(e, dict) and str(e.get("url") or "").strip()]
        if not token or not edges:
            raise EasyStreamError(i18n.tr("viewer-token sin token o sin servidores"))

        def _weight(edge: dict) -> float:
            try:
                return float(edge.get("weight") or 0)
            except (TypeError, ValueError):
                return 0.0

        edge = max(edges, key=_weight)
        return str(edge["url"]), token

    async def _record_easy(self, sub: str, username: str, session_dir: Path,
                           stop_event: asyncio.Event | None) -> None:
        """Graba la emisión WebSocket: inicios, claves y fragmentos cifrados en video/.

        Si la conexión se corta (la emisión deja de mandar datos unos segundos), se
        reconecta y sigue en la misma sesión. Si el servidor cambia de formato a mitad
        (otra capa, resolución o clave), tampoco se cierra: se abre un tramo nuevo con su
        propio inicio en la misma carpeta y el posprocesado los une (mismo formato) o los
        guarda por separado. Antes se cerraba la sesión y un cambio de resolución dejaba
        vídeos de pocos segundos.

        Los fragmentos se agrupan en ficheros de ~2 s: EasyStream manda ~30 fragmentos por
        segundo y escribir uno por fragmento (miles de ficheros por sesión) hacía muy lento
        el render y el arranque tras un cierre inesperado.
        """
        video = session_dir / "video"
        video.mkdir(parents=True, exist_ok=True)
        grace = float(self.settings.get("grace_period_seconds", 40))
        setup_timeout, media_timeout = _easy_timeouts(
            float(self.settings.get("stall_seconds", 90) or 0))
        headers = {
            **self.headers,
            "Referer": f"https://www.amateur.tv/{username}",
            "Origin": ORIGIN,
        }
        batch_seconds = 2.0
        batch_max_bytes = 4 * 1024 * 1024
        written_files = 0
        batch = bytearray()
        batch_started = 0.0
        part = 0
        current_sig: tuple | None = None
        current_key: str | None = None
        current_init: bytes | None = None
        pending_init: bytes | None = None
        pending_key: str | None = None
        pending_started = 0.0
        parts: list[dict] = []
        idle_rounds = 0
        discard = False  # el servidor manda solo audio: se tira hasta que vuelva el vídeo
        discard_since = 0.0
        audio_only_seen = False
        audio_only_limit = _audio_only_grace(
            float(self.settings.get("stall_seconds", 90) or 0))

        async def flush_batch() -> None:
            """Vuelca los fragmentos acumulados en el siguiente .m4s (2 s o 4 MB).

            Escribe a temporal y renombra de forma atómica; solo avanza el número de fichero
            cuando el disco confirma la escritura, para no dejar huecos ni ficheros a medias.
            """
            nonlocal written_files, batch_started
            if not batch:
                return
            data = bytes(batch)
            dest = video / f"{written_files + 1:06d}.m4s"
            tmp = dest.with_name(dest.name + ".part")

            def _write() -> None:
                tmp.write_bytes(data)
                os.replace(tmp, dest)

            loop = asyncio.get_running_loop()
            write_future = loop.run_in_executor(None, _write)
            try:
                await asyncio.shield(write_future)
            except asyncio.CancelledError:
                try:
                    await write_future
                except Exception:
                    pass
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            except BaseException:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            batch.clear()
            written_files += 1
            batch_started = 0.0

        def stage(init: bytes, key: str | None) -> None:
            """Deja un inicio pendiente hasta que llegue el primer fragmento que le toca."""
            nonlocal pending_init, pending_key, pending_started
            pending_init, pending_key, pending_started = init, key, time.time()

        async def start_pending_part() -> bool:
            """Abre un tramo con el inicio pendiente si el formato cambió de verdad.

            Se hace al llegar el primer fragmento, no al recibir el inicio: el servidor
            manda un inicio de la capa por defecto antes de confirmar la elegida, y ese
            inicio no debe quedar como un tramo vacío ni descuadrado con sus fragmentos.

            Devuelve False si el fragmento no se puede guardar (inicio solo de audio).
            """
            nonlocal part, current_sig, current_key, current_init, pending_init, pending_key, discard
            nonlocal discard_since, audio_only_seen
            if pending_init is None:
                return not discard
            init, key = pending_init, pending_key
            sig = format_signature(init)
            if part and sig == current_sig and key == current_key:
                # El servidor reenvía el mismo formato (p. ej. tras un rato solo de audio):
                # ya vuelve el vídeo, se sigue en el tramo actual en vez de descartar todo.
                pending_init = pending_key = None
                if discard:
                    discard = False
                    discard_since = 0.0
                    audio_only_seen = False
                return True
            # Un formato nuevo (o un rato solo de audio) empieza después de guardar lo que
            # quedaba del tramo anterior, para que ningún fragmento caiga en el tramo erróneo.
            await flush_batch()
            pending_init = pending_key = None
            if not has_video(init):
                # Sin pista de vídeo no se puede unir con lo anterior (ffmpeg no encuentra
                # el stream). Se descarta ese rato de audio y se sigue con el siguiente tramo.
                if not discard:
                    print(i18n.tr("[i] {user}: la emisión manda solo audio; se descarta hasta que vuelva el vídeo",
                                  user=username))
                    discard_since = time.monotonic()
                discard = True
                audio_only_seen = True
                return False
            discard = False
            discard_since = 0.0
            audio_only_seen = False
            index = part
            part += 1
            await asyncio.to_thread((video / f"{index:06d}_init.mp4").write_bytes, init)
            key_name = None
            if key:
                key_name = f"{index:06d}_key.bin"
                await asyncio.to_thread((video / key_name).write_text, key)
            parts.append({
                "init": f"{index:06d}_init.mp4",
                "key": key_name,
                "first": written_files + 1,
                "started": pending_started or time.time(),
            })
            current_sig, current_key, current_init = sig, key, init
            await asyncio.to_thread(_write_parts_manifest, video, list(parts))
            return True

        while stop_event is None or not stop_event.is_set():
            client: EasyStreamClient | None = None
            got = 0
            try:
                async def _setup():
                    nonlocal client
                    edge_url, token = await self._viewer_ref(username)
                    client = EasyStreamClient(self.session, edge_url, token, sub, headers,
                                              media_timeout=media_timeout)
                    access = await client.connect(timeout=setup_timeout)
                    if not access.recordable:
                        return access
                    init, key = await client.prepare(timeout=setup_timeout)
                    stage(init, key)
                    return access

                access = await asyncio.wait_for(_setup(), timeout=setup_timeout)
                if not access.recordable:
                    why = access.reason or access.media or i18n.tr("sin acceso")
                    if str(access.media or "").lower() in ("", "none"):
                        self.unrecordable[username.lower()] = (
                            f"En directo, pero la emisión no está disponible ahora mismo ({why})"
                        )
                    else:
                        self.unrecordable[username.lower()] = (
                            f"En directo, pero solo se puede ver {access.media}: no se puede grabar"
                        )
                    return

                async def on_init(new_init: bytes, easy: EasyStreamClient = client) -> None:
                    base_init = pending_init if pending_init is not None else current_init
                    base_key = pending_key if pending_init is not None else current_key
                    kid = kid_from_init(new_init)
                    new_key = base_key
                    if kid and (base_init is None or kid != kid_from_init(base_init)):
                        new_key = await easy._request_key(kid)
                    stage(new_init, new_key)

                async for data in client.frames(stop_event, on_init=on_init):
                    if not await start_pending_part():
                        # Tramo solo de audio: no se guarda. Si dura más que la gracia,
                        # se reconecta para no dejar la sesión colgada hasta el vigilante.
                        if discard and discard_since and time.monotonic() - discard_since >= audio_only_limit:
                            print(i18n.tr("[i] {user}: la emisión sigue solo con audio; se reintenta la conexión",
                                          user=username))
                            break
                        continue
                    got += 1
                    # Ya hay medios reales: el motivo de "no grabable" anterior ya no aplica.
                    self.unrecordable.pop(username.lower(), None)
                    if not batch:
                        batch_started = time.monotonic()
                    batch.extend(data)
                    if len(batch) >= batch_max_bytes or time.monotonic() - batch_started >= batch_seconds:
                        try:
                            await flush_batch()
                        except OSError as exc:
                            print(i18n.tr("[!] {user}: error guardando un fragmento de AmateurTV ({exc}); se reintenta",
                                          user=username, exc=exc))
                            await asyncio.sleep(0.5)
                            try:
                                await flush_batch()
                            except OSError as exc2:
                                print(i18n.tr("[!] {user}: no se pudo guardar la grabación de AmateurTV ({exc}); se cierra",
                                              user=username, exc=exc2))
                                return
            except EasyStreamError as exc:
                text = str(exc)
                if any(w in text for w in (
                    "stream_unavailable", "emisión terminó", "not available",
                    "stream ended before",
                )):
                    # La sala figura en directo pero el servidor no ofrece la emisión (show
                    # terminado, reinicio del codificador o privado): no es un fallo de la app.
                    print(i18n.tr("[i] {user}: AmateurTV no ofrece la emisión ahora mismo ({text}); se reintenta",
                                  user=username, text=text))
                else:
                    print(i18n.tr("[!] {user}: conexión de AmateurTV interrumpida ({text}); se reintenta",
                                  user=username, text=text))
            except asyncio.CancelledError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                raw = str(exc).strip()
                if isinstance(exc, asyncio.TimeoutError):
                    text = i18n.tr("tiempo de espera agotado")
                else:
                    text = f"{type(exc).__name__}: {raw}" if raw else type(exc).__name__
                print(i18n.tr("[!] {user}: conexión de AmateurTV interrumpida ({text}); se reintenta",
                              user=username, text=text))
            except OSError as exc:
                print(i18n.tr("[!] {user}: no se pudo guardar la grabación de AmateurTV ({exc}); se cierra",
                              user=username, exc=exc))
                return
            finally:
                try:
                    await flush_batch()
                except OSError as exc:
                    print(i18n.tr("[!] {user}: no se pudo guardar el último fragmento de AmateurTV ({exc})",
                                  user=username, exc=exc))
                finally:
                    if client is not None:
                        try:
                            await client.close()
                        except Exception:
                            pass
            if stop_event is not None and stop_event.is_set():
                return
            idle_rounds = 0 if got else idle_rounds + 1
            if idle_rounds >= 2:
                if audio_only_seen:
                    self.unrecordable.setdefault(
                        username.lower(),
                        "En directo, pero AmateurTV solo env\u00eda audio ahora mismo: no se puede grabar",
                    )
                else:
                    self.unrecordable.setdefault(username.lower(), (
                        "En directo, pero AmateurTV no ofrece la emisi\u00f3n (el show puede haber terminado o estar en privado)"
                    ))
                print(i18n.tr("[i] {user}: sin datos tras varios intentos; se cierra la grabaci\u00f3n",
                              user=username))
                return
            await asyncio.sleep(_retry_delay(idle_rounds))

    async def _fetch_text(self, url: str) -> str | None:
        if not await safe_remote_url(url):
            return None
        host = urlsplit(url).netloc
        remaining = _HostThrottle.cooldown_remaining(host)
        if remaining > 0:
            raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                      platform=self.name), retry_after=remaining)
        if self.api_min_interval > 0:
            await _HostThrottle.wait(host, self.api_min_interval, priority=10)
        status: int | None = None
        try:
            async with safe_aiohttp_get(
                self.session, url, validate=safe_remote_url,
                headers=self.headers, timeout=15,
            ) as resp:
                status = resp.status
                if status == 429:
                    _HostThrottle.set_cooldown(host, 90.0)
                    raise RateLimited(i18n.tr("{platform} bloquea por exceso de peticiones (429)",
                                              platform=self.name), retry_after=90.0)
                if status == 200:
                    # Tope de manifiesto (W-03): leer por bloques y rechazar si se supera.
                    raw = await read_limited_response(resp, MAX_MANIFEST_BYTES)
                    if raw is not None:
                        return FetchedText(
                            raw.decode("utf-8", "replace"),
                            response_final_url(resp, url),
                        )
        except RateLimited:
            raise
        except UnsafeRemoteUrl:
            return None
        except Exception:
            status = None
        if status is None or status in (403, 503):
            fetched = await self._browser_fetch(url, headers=self.headers, timeout=15)
            if fetched is not None and fetched[0] == 200:
                final_url = getattr(fetched, "final_url", None) or url
                return FetchedText(
                    fetched[2].decode("utf-8", "replace"), final_url,
                )
        return None

    @staticmethod
    def _playlist_cache_key(playlist_url: str) -> str:
        """Clave sin query: el servidor rota tokens en la URL de la misma lista."""
        try:
            parts = urlsplit(playlist_url)
            return f"{parts.scheme}://{parts.netloc}{parts.path}"
        except ValueError:
            return playlist_url.split("?", 1)[0]

    async def _is_encrypted(self, playlist_url: str) -> bool | None:
        """True si la emisión lleva cifrado. Si es una playlist maestra, la clave suele ir en la
        variante, así que se mira también la primera. None si no se pudo leer la lista (red o
        bloqueo); False solo si se leyó y se puede descargar sin cifrado."""
        key = self._playlist_cache_key(playlist_url)
        cache = getattr(self, "_encryption_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self._encryption_cache = cache
        now = time.monotonic()
        hit = cache.get(key)
        if isinstance(hit, tuple) and hit[1] > now:
            return bool(hit[0])

        result = await self._probe_encrypted(playlist_url)
        if result is not None:
            if len(cache) > 512:
                cache.clear()
            cache[key] = (result, now + ENCRYPTION_CACHE_TTL)
        return result

    async def _probe_encrypted(self, playlist_url: str) -> bool | None:
        text = await self._fetch_text(playlist_url)
        if text is None:
            return None
        if not is_hls_playlist(text):
            return None

        def has_key(t: str) -> bool:
            # SAMPLE-AES con URI de clave es grabable: la clave es pública y ffmpeg descifra
            for ln in t.splitlines():
                if not ln.startswith(("#EXT-X-KEY", "#EXT-X-SESSION-KEY")):
                    continue
                method = (self._extract_attr(ln, "METHOD") or "NONE").upper()
                if method == "NONE":
                    continue
                if method == "SAMPLE-AES" and self._extract_attr(ln, "URI"):
                    continue
                return True
            return False

        if has_key(text):
            return True
        if "#EXT-X-STREAM-INF" in text:
            lines = text.splitlines()
            variant = next(
                (lines[i + 1].strip() for i, ln in enumerate(lines[:-1])
                 if ln.startswith("#EXT-X-STREAM-INF") and lines[i + 1].strip() and not lines[i + 1].startswith("#")),
                None,
            )
            if variant:
                base_url = getattr(text, "final_url", None) or playlist_url
                sub = await self._fetch_text(urljoin(base_url, variant))
                if sub is None or not is_hls_playlist(sub):
                    return None
                return has_key(sub)
        return False
