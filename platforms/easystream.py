"""Protocolo EasyStream de AmateurTV (WebSocket con fMP4 y ClearKey).

Las salas `easystream` no publican HLS grabable: el servidor manda por WebSocket un
segmento de inicio (ftyp+moov) y después pares moof/mdat. El vídeo va cifrado con
ClearKey (cbcs); el identificador de clave (KID) está en el `tenc` del inicio y el
servidor entrega la clave a quien la pide. ffmpeg descifra al unir si se le pasa la
clave con `-decryption_key`.
"""
import asyncio
import base64
from collections import deque
import json
from dataclasses import dataclass

import aiohttp

from core import i18n


class EasyStreamError(Exception):
    """La sesión EasyStream no se pudo abrir o el servidor la rechazó."""


@dataclass(frozen=True)
class Access:
    access: str
    reason: str
    media: str

    @property
    def recordable(self) -> bool:
        return self.media == "all"


def is_init(data: bytes) -> bool:
    """True para el segmento de inicio de un fMP4 (ftyp + moov)."""
    return len(data) >= 8 and data[4:8] in (b"ftyp", b"moov")


_MEDIA_BOX_TYPES = {
    b"moof", b"mdat", b"styp", b"sidx", b"emsg", b"prft", b"free", b"skip", b"uuid",
}


def is_media_fragment(data: bytes) -> bool:
    """True si el binario parece un fragmento fMP4 completo (cajas de nivel superior)."""
    if len(data) < 8:
        return False
    offset = 0
    seen = False
    total = len(data)
    while offset + 8 <= total:
        size = int.from_bytes(data[offset:offset + 4], "big")
        typ = data[offset + 4:offset + 8]
        header = 8
        if size == 1:
            if offset + 16 > total:
                return False
            size = int.from_bytes(data[offset + 8:offset + 16], "big")
            header = 16
        elif size == 0:
            size = total - offset
        if size < header or offset + size > total or typ not in _MEDIA_BOX_TYPES:
            return False
        seen = True
        offset += size
    return seen and offset == total


def has_moov(data: bytes) -> bool:
    """True si el inicio trae de verdad un `moov` (un inicio a medias no sirve para unir)."""
    i = 0
    while i + 8 <= len(data):
        size = int.from_bytes(data[i:i + 4], "big")
        if data[i + 4:i + 8] == b"moov":
            return True
        if size < 8:
            return False
        i += size
    return False


def _box(data: bytes, box_type: bytes) -> tuple[int, int] | None:
    """(inicio, tamaño) de la primera caja de nivel superior del tipo dado."""
    index = data.find(box_type)
    while index >= 4:
        start = index - 4
        size = int.from_bytes(data[start:index], "big")
        if 8 <= size <= len(data) - start and data[start + 4:start + 8] == box_type:
            return start, size
        index = data.find(box_type, index + 1)
    return None


def kid_from_init(data: bytes) -> bytes | None:
    """KID del `tenc` del segmento de inicio, si va cifrado."""
    found = _box(data, b"tenc")
    if found is None:
        return None
    start, size = found
    if size < 31:
        return None
    version = data[start + 8]
    # Cabecera FullBox (4) + reservado/cifrado; el KID ocupa los últimos 16 bytes de la parte fija
    offset = start + (16 if version > 0 else 15)
    kid = data[offset:offset + 16]
    return kid if len(kid) == 16 else None


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _boxes(data: bytes, start: int, end: int):
    """Cajas de nivel superior entre `start` y `end` (como en core/fmp4_fix.py)."""
    i = start
    while i + 8 <= end:
        size = int.from_bytes(data[i:i + 4], "big")
        typ = data[i + 4:i + 8]
        hdr = 8
        if size == 1:
            if i + 16 > end:
                return
            size = int.from_bytes(data[i + 8:i + 16], "big")
            hdr = 16
        elif size == 0:
            size = end - i
        if size < hdr or i + size > end:
            return
        yield typ, i + hdr, i + size
        i += size


_CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}


def _signature_parts(data: bytes, start: int, end: int):
    for typ, b, e in _boxes(data, start, end):
        if typ == b"tkhd":
            ver = data[b]
            tid = int.from_bytes(data[b + (20 if ver == 1 else 12):][:4], "big")
            yield ("tkhd", tid, bytes(data[e - 8:e]))  # ancho y alto van al final
        elif typ == b"mdhd":
            ver = data[b]
            yield ("mdhd", int.from_bytes(data[b + (20 if ver == 1 else 12):][:4], "big"))
        elif typ == b"stsd":
            yield ("stsd", bytes(data[b:e]))  # códecs y configuración de cada pista
        elif typ in _CONTAINERS:
            yield from _signature_parts(data, b, e)


def format_signature(init: bytes) -> tuple:
    """Lo que define una emisión para poder seguir grabándola: KID, pistas, códecs y tiempos.

    El servidor reenvía el segmento de inicio cada pocos minutos (para quien entra tarde);
    sus bytes cambian aunque la emisión siga igual. Comparando esto en vez del contenido
    entero se distingue un reenvío de un cambio real de capa, resolución o clave.
    """
    return (kid_from_init(init), tuple(_signature_parts(init, 0, len(init))))


def same_format(a: bytes, b: bytes) -> bool:
    """True si dos segmentos de inicio describen la misma emisión grabable."""
    return format_signature(a) == format_signature(b)



def license_key(payload: str, kid: bytes) -> str:
    """Clave hex para `kid` dentro del payload de un mensaje `license`."""
    try:
        doc = json.loads(base64.b64decode(payload))
    except (ValueError, TypeError) as exc:
        raise EasyStreamError(i18n.tr("licencia no válida: {exc}", exc=exc)) from exc
    for entry in doc.get("keys") or []:
        if entry.get("kid") in (b64url(kid), kid.hex()):
            try:
                return b64url_decode(entry["k"]).hex()
            except (KeyError, ValueError) as exc:
                raise EasyStreamError(i18n.tr("clave no válida en la licencia: {exc}", exc=exc)) from exc
    raise EasyStreamError(i18n.tr("la licencia no trae la clave pedida"))


class EasyStreamClient:
    """Una conexión de espectador: suscribirse, elegir la mejor capa y pedir la clave."""

    def __init__(self, session: aiohttp.ClientSession, edge_url: str, token: str, sub: str,
                 headers: dict, media_timeout: float = 40.0):
        self.session = session
        self.edge_url = edge_url
        self.token = token
        self.sub = sub
        self.headers = headers
        self.media_timeout = media_timeout
        self.ws: aiohttp.ClientWebSocketResponse | None = None
        self.stream: str | None = None
        self.layers: list[int] = []
        self.selected_layer = 0
        self.layer_confirmed = False
        self.init: bytes | None = None
        # Fragmentos que llegan mientras se espera la clave de una licencia.
        self._pending_binary: deque[bytes] = deque()

    async def close(self) -> None:
        if self.ws is not None and not self.ws.closed:
            await self.ws.close()

    async def _send(self, doc: dict) -> None:
        if self.ws is None:
            raise EasyStreamError(i18n.tr("WebSocket sin abrir"))
        await self.ws.send_str(json.dumps(doc, separators=(",", ":")))

    @staticmethod
    def _decode(msg: aiohttp.WSMessage) -> dict:
        try:
            doc = json.loads(msg.data)
        except ValueError as exc:
            raise EasyStreamError(i18n.tr("mensaje de control no válido: {exc}", exc=exc)) from exc
        return doc if isinstance(doc, dict) else {}

    @staticmethod
    def _control_error(doc: dict) -> EasyStreamError:
        return EasyStreamError(f"{doc.get('code') or doc.get('type')}: {doc.get('message') or ''}".strip(": "))

    async def connect(self, timeout: float = 20.0) -> Access:
        """Abre la sesión y devuelve qué permite ver el servidor a este espectador."""
        self.ws = await self.session.ws_connect(self.edge_url, headers=self.headers, timeout=timeout)
        await self._send({"type": "subscribe", "token": self.token, "sub": self.sub})
        while True:
            try:
                msg = await self.ws.receive(timeout=timeout)
            except asyncio.TimeoutError as exc:
                raise EasyStreamError(i18n.tr("sin respuesta al suscribirse")) from exc
            if msg.type == aiohttp.WSMsgType.BINARY:
                continue  # el vídeo puede empezar antes de la respuesta de acceso
            if msg.type != aiohttp.WSMsgType.TEXT:
                raise EasyStreamError(i18n.tr("WebSocket cerrado ({state})", state=msg.type.name))
            doc = self._decode(msg)
            kind = doc.get("type")
            if kind == "subscribed":
                await self._on_subscribed(doc)
            elif kind == "access":
                return Access(str(doc.get("access") or ""), str(doc.get("reason") or ""),
                              str(doc.get("media") or ""))
            elif kind == "error":
                raise self._control_error(doc)
            elif kind == "end":
                raise EasyStreamError(i18n.tr("la emisión terminó antes de conceder acceso"))

    async def _on_subscribed(self, doc: dict) -> None:
        self.stream = str(doc.get("stream") or "")
        self.layers = [int(n) for n in doc.get("layers") or []]
        self.selected_layer = max(self.layers) if self.layers else 0
        if not self.stream:
            raise EasyStreamError(i18n.tr("respuesta `subscribed` sin identificador de emisión"))
        default_layer = int(doc.get("layer") or 0)
        self.layer_confirmed = self.selected_layer == default_layer
        await self._send({"type": "select", "stream": self.stream, "layer": self.selected_layer})
        await self._send({"type": "want", "stream": self.stream, "media": "all"})

    async def prepare(self, timeout: float = 20.0) -> tuple[bytes, str | None]:
        """Espera el inicio de la capa elegida y su clave de descifrado."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            try:
                msg = await self.ws.receive(timeout=max(0.1, deadline - loop.time()))
            except asyncio.TimeoutError as exc:
                raise EasyStreamError(i18n.tr("sin segmento de inicio de la capa elegida")) from exc
            if msg.type == aiohttp.WSMsgType.TEXT:
                doc = self._decode(msg)
                kind = doc.get("type")
                if kind == "layer":
                    self.layer_confirmed = True
                elif kind == "error":
                    raise self._control_error(doc)
                elif kind == "end":
                    raise EasyStreamError(i18n.tr("la emisión terminó antes del primer segmento"))
                continue
            if msg.type != aiohttp.WSMsgType.BINARY:
                raise EasyStreamError(i18n.tr("WebSocket cerrado ({state})", state=msg.type.name))
            if not self.layer_confirmed:
                continue  # aún llega la capa por defecto
            data = bytes(msg.data)
            if not is_init(data) or not has_moov(data):
                continue
            self.init = data
            kid = kid_from_init(data)
            key = await self._request_key(kid) if kid else None
            return data, key
        raise EasyStreamError(i18n.tr("sin segmento de inicio de la capa elegida"))

    async def _request_key(self, kid: bytes, timeout: float = 15.0) -> str:
        payload = base64.b64encode(
            json.dumps({"kids": [b64url(kid)], "type": "temporary"}).encode()
        ).decode("ascii")
        await self._send({"type": "license", "stream": self.stream, "system": "clearkey",
                          "kid": kid.hex(), "payload": payload})
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            try:
                msg = await self.ws.receive(timeout=max(0.1, deadline - loop.time()))
            except asyncio.TimeoutError as exc:
                raise EasyStreamError(i18n.tr("sin clave de descifrado")) from exc
            if msg.type != aiohttp.WSMsgType.TEXT:
                if msg.type != aiohttp.WSMsgType.BINARY:
                    raise EasyStreamError(i18n.tr("WebSocket cerrado ({state})", state=msg.type.name))
                data = bytes(msg.data)
                if data:
                    self._pending_binary.append(data)
                continue
            doc = self._decode(msg)
            kind = doc.get("type")
            if kind == "license":
                return license_key(str(doc.get("payload") or ""), kid)
            if kind == "error":
                raise self._control_error(doc)
            if kind == "end":
                raise EasyStreamError(i18n.tr("la emisión terminó antes de la clave"))
        raise EasyStreamError(i18n.tr("sin clave de descifrado"))

    async def frames(self, stop_event: asyncio.Event | None = None, on_init=None):
        """Fragmentos multimedia posteriores al inicio, hasta `stop_event`, cierre o cambio de capa.

        Si se pasa `on_init` (una función asíncrona), un cambio real de inicio no corta la
        grabación: se avisa con `await on_init(data)` y se sigue con los fragmentos. Así una
        emisión que cambia de capa o resolución a mitad se puede seguir grabando por tramos.

        Los mensajes binarios vacíos o que no son un fragmento fMP4 completo (latidos o
        datos sueltos) se ignoran y no cuentan como actividad para el plazo de inactividad.
        """
        loop = asyncio.get_running_loop()
        last_data = loop.time()
        while True:
            if stop_event is not None and stop_event.is_set():
                return
            if self._pending_binary:
                data = self._pending_binary.popleft()
            else:
                elapsed = loop.time() - last_data
                if elapsed > self.media_timeout:
                    return
                try:
                    # Despertar al menos una vez por segundo para mirar stop_event, pero sin
                    # pasarse del plazo de medios: si el servidor solo manda latidos o textos,
                    # la emisión ya no tiene vídeo y hay que cerrar para reconectar.
                    wait = max(0.05, min(1.0, self.media_timeout - elapsed))
                    msg = await self.ws.receive(timeout=wait)
                except asyncio.TimeoutError:
                    # Sin datos durante media_timeout: la emisión se cortó. Mientras tanto se
                    # revisa stop_event cada segundo para que parar sea inmediato.
                    if loop.time() - last_data > self.media_timeout:
                        return
                    continue
                if msg.type == aiohttp.WSMsgType.TEXT:
                    doc = self._decode(msg)
                    kind = doc.get("type")
                    if kind == "end":
                        return
                    if kind == "error":
                        raise self._control_error(doc)
                    continue
                if msg.type != aiohttp.WSMsgType.BINARY:
                    return
                data = bytes(msg.data)
            if not data:
                continue  # latido binario vacío
            if is_init(data):
                # El servidor reenvía el inicio cada pocos minutos para quien entra tarde.
                # Si describe la misma emisión, se ignora; si cambia de verdad (capa,
                # resolución o clave), se avisa para abrir otro tramo y se sigue grabando.
                if not has_moov(data):
                    continue  # inicio incompleto: no se usa ni como tramo nuevo
                if self.init is not None and same_format(self.init, data):
                    continue
                if on_init is None:
                    return
                self.init = data
                await on_init(data)
                continue
            if not is_media_fragment(data):
                continue  # datos sueltos/latidos: ni se graban ni reinician la inactividad
            # Solo un fragmento de vídeo real cuenta como actividad de medios; los textos,
            # inicios reenviados o latidos no deben mantener viva una emisión parada.
            last_data = loop.time()
            yield data
