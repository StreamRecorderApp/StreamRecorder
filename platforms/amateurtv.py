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
from pathlib import Path
import re
from urllib.parse import urljoin

from platforms.base import BasePlatform
from platforms.easystream import EasyStreamClient, EasyStreamError, format_signature
from core.config_manager import ffmpeg_proxy_args

API_URL = "https://www.amateur.tv/v3/readmodel/show/{user}/es"
VIEWER_TOKEN_URL = "https://www.amateur.tv/v3/readmodel/easystream/viewer-token"
ORIGIN = "https://www.amateur.tv"
EASY_SCHEME = "easystream://"


class AmateurTVPlatform(BasePlatform):
    name = "AmateurTV"

    async def get_stream_url(self, username: str) -> str | None:
        clean_user = username.strip().strip("/")
        headers = {
            **self.headers,
            "Accept": "application/json, */*",
            "Referer": f"https://www.amateur.tv/{clean_user}",
        }
        try:
            async with self.session.get(API_URL.format(user=clean_user), headers=headers, timeout=15) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
        except Exception:
            return None

        if not isinstance(data, dict) or str(data.get("status", "")).lower() != "online":
            self.unrecordable.pop(clean_user.lower(), None)
            return None
        if data.get("isPublic") is False:
            return None  # en privado: no hay emisión pública que grabar

        key = clean_user.lower()
        sub = str((data.get("easystream") or {}).get("sub") or "").strip()
        if str(data.get("piece") or "").lower() == "easystream":
            if sub:
                # Su HLS no es grabable: la emisión real va por WebSocket
                self.unrecordable.pop(key, None)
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
        # Se prueban todas las variantes: alguna puede ir sin cifrar aunque otra lo esté
        for url in candidates:
            if ".m3u8" not in url or "dummy" in url or url in seen:
                continue
            seen.add(url)
            if await self._is_encrypted(url):
                encrypted = True
                continue
            self.unrecordable.pop(key, None)
            return url
        if encrypted:
            # Todas las variantes llevan cifrado sin clave pública: no se graba
            self.unrecordable[key] = "En directo, pero AmateurTV cifra la emisión sin clave pública: no se puede grabar"
        return None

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
        """
        video = session_dir / "video"
        video.mkdir(parents=True, exist_ok=True)
        headers = "".join(f"{k}: {v}\r\n" for k, v in self.headers.items())
        ffmpeg = str(self.settings.get("ffmpeg_path") or "ffmpeg")
        cmd = [
            ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
            "-rw_timeout", "30000000", "-user_agent", self.headers.get("User-Agent", ""),
            "-headers", headers, *ffmpeg_proxy_args(self.settings), "-i", stream_url,
            "-map", "0:v?", "-map", "0:a?", "-dn", "-c", "copy",
            "-f", "segment", "-segment_time", "2", "-segment_format", "mpegts",
            "-reset_timestamps", "1", "-segment_start_number", "1",
            str(video / "%06d.ts"),
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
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
        async with self.session.get(VIEWER_TOKEN_URL, headers=headers, timeout=15) as resp:
            if resp.status != 200:
                raise EasyStreamError(f"viewer-token devolvió HTTP {resp.status}")
            data = await resp.json(content_type=None)
        body = (data or {}).get("body") or {}
        token = str(body.get("token") or "")
        edges = [e for e in body.get("edges") or [] if isinstance(e, dict) and e.get("url")]
        if not token or not edges:
            raise EasyStreamError("viewer-token sin token o sin servidores")
        edge = max(edges, key=lambda e: float(e.get("weight") or 0))
        return str(edge["url"]), token

    async def _record_easy(self, sub: str, username: str, session_dir: Path,
                           stop_event: asyncio.Event | None) -> None:
        """Graba la emisión WebSocket: inicio, clave y fragmentos cifrados en video/.

        Si la conexión se corta (la emisión deja de mandar datos unos segundos), se
        reconecta y sigue en la misma sesión: así no salen trozos de pocos minutos.
        """
        video = session_dir / "video"
        video.mkdir(parents=True, exist_ok=True)
        grace = float(self.settings.get("grace_period_seconds", 40))
        headers = {
            **self.headers,
            "Referer": f"https://www.amateur.tv/{username}",
            "Origin": ORIGIN,
        }
        n = 0
        first_sig: tuple | None = None
        first_key: str | None = None
        idle_rounds = 0
        while stop_event is None or not stop_event.is_set():
            client: EasyStreamClient | None = None
            got = 0
            try:
                edge_url, token = await self._viewer_ref(username)
                client = EasyStreamClient(self.session, edge_url, token, sub, headers, media_timeout=grace)
                access = await client.connect()
                if not access.recordable:
                    self.unrecordable[username.lower()] = (
                        f"En directo, pero solo se puede ver {access.media or access.reason}: no se puede grabar"
                    )
                    return
                init, key = await client.prepare()
                sig = format_signature(init)
                if first_sig is None:
                    first_sig = sig
                    first_key = key
                    if key:
                        await asyncio.to_thread((video / "000000_key.bin").write_text, key)
                    await asyncio.to_thread((video / "000000_init.mp4").write_bytes, init)
                elif sig != first_sig or (key and first_key and key != first_key):
                    # Otra capa, resolución o clave: el inicio ya no encaja con lo grabado; se
                    # cierra esta sesión y el motor abrirá una nueva.
                    print(f"[i] {username}: la emisión cambió de formato; se cierra esta grabación")
                    return
                async for data in client.frames(stop_event):
                    n += 1
                    got += 1
                    await asyncio.to_thread((video / f"{n:06d}.m4s").write_bytes, data)
            except EasyStreamError as exc:
                print(f"[!] {username}: conexión de AmateurTV interrumpida ({exc}); se reintenta")
            finally:
                if client is not None:
                    await client.close()
            if stop_event is not None and stop_event.is_set():
                return
            idle_rounds = 0 if got else idle_rounds + 1
            if idle_rounds >= 3:
                print(f"[i] {username}: sin datos tras varios intentos; se cierra la grabación")
                return
            await asyncio.sleep(2)

    async def _fetch_text(self, url: str) -> str | None:
        try:
            async with self.session.get(url, headers=self.headers, timeout=15) as resp:
                if resp.status != 200:
                    return None
                return await resp.text()
        except Exception:
            return None

    async def _is_encrypted(self, playlist_url: str) -> bool:
        """True si la emisión lleva cifrado. Si es una playlist maestra, la clave suele ir en la
        variante, así que se mira también la primera. Si no se puede leer, se toma por cifrada
        (mejor no grabar que guardar un vídeo inservible)."""
        text = await self._fetch_text(playlist_url)
        if text is None:
            return True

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
                sub = await self._fetch_text(urljoin(playlist_url, variant))
                return sub is None or has_key(sub)
        return False
