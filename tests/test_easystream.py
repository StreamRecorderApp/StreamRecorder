import asyncio
import struct
from types import SimpleNamespace

import aiohttp

from platforms.easystream import EasyStreamClient, format_signature, same_format

KID = bytes(range(16))


def _box(typ: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), typ) + payload


def _tkhd(track_id: int, width: int, height: int) -> bytes:
    body = b"\x00\x00\x00\x00"          # versión + flags
    body += b"\x00" * 8                 # creación y modificación
    body += struct.pack(">I", track_id)
    body += b"\x00" * 4                 # reserved
    body += b"\x00" * 4                 # duración
    body += b"\x00" * 8                 # reserved
    body += b"\x00" * 2 * 4             # capa, grupo, volumen, reserved
    body += b"\x00" * 36                # matriz
    body += struct.pack(">II", width << 16, height << 16)
    return _box(b"tkhd", body)


def _mdhd(timescale: int) -> bytes:
    body = b"\x00\x00\x00\x00"          # versión + flags
    body += b"\x00" * 8                 # creación y modificación
    body += struct.pack(">I", timescale)
    body += b"\x00" * 4                 # duración
    body += b"\x00" * 4                 # idioma y reserved
    return _box(b"mdhd", body)


def _hdlr(kind: bytes) -> bytes:
    # versión+flags (4) + predefinido (4) + tipo de manejador (4) + resto
    return _box(b"hdlr", b"\x00" * 8 + kind + b"\x00" * 12)


def _init(kid: bytes = KID, codec: bytes = b"avcC-1", res: tuple = (720, 1280),
          timescale: int = 90000, extra: bytes = b"") -> bytes:
    tenc = _box(b"tenc", b"\x00" + b"\x00" * 6 + kid)
    entry = _box(b"avc1", codec + _box(b"sinf", _box(b"schi", tenc)))
    stsd = _box(b"stsd", b"\x00\x00\x00\x00" + struct.pack(">I", 1) + entry)
    trak = _box(b"trak", _tkhd(1, *res) + _box(b"mdia", _mdhd(timescale) + _hdlr(b"vide") +
                                              _box(b"minf", _box(b"stbl", stsd))))
    return _box(b"ftyp", b"iso6") + _box(b"moov", trak + extra)


def _audio_init() -> bytes:
    """Inicio solo de audio, como los que manda EasyStream con la cámara apagada."""
    trak = _box(b"trak", _tkhd(2, 0, 0) + _box(b"mdia", _mdhd(48000) + _hdlr(b"soun")))
    return _box(b"ftyp", b"iso6") + _box(b"moov", trak)


def test_resenviar_el_inicio_con_la_misma_emision_es_igual():
    # El servidor reenvía el inicio cada pocos minutos: cambian bytes fuera de lo importante
    a = _init(extra=_box(b"mvex", _box(b"mehd", b"\x00" * 8)))
    b = _init(extra=_box(b"mvex", _box(b"mehd", b"\x00" * 4 + b"\x01\x02\x03\x04")))
    assert a != b
    assert same_format(a, b)


def test_cambiar_de_codigo_no_es_la_misma_emision():
    assert not same_format(_init(codec=b"avcC-1"), _init(codec=b"avcC-2"))


def test_cambiar_de_clave_no_es_la_misma_emision():
    assert not same_format(_init(kid=KID), _init(kid=bytes(16)))


def test_cambiar_de_resolucion_no_es_la_misma_emision():
    assert not same_format(_init(res=(720, 1280)), _init(res=(1080, 1920)))


def test_cambiar_la_escala_de_tiempo_no_es_la_misma_emision():
    assert not same_format(_init(timescale=90000), _init(timescale=1000))


def test_la_firma_incluye_la_clave():
    kid, parts = format_signature(_init(kid=KID))
    assert kid == KID
    assert any(p[0] == "stsd" for p in parts)


class _FakeWS:
    """WebSocket de mentira: entrega los mensajes dados y luego se cierra."""

    def __init__(self, messages):
        self.messages = list(messages)
        self.closed = False

    async def receive(self, timeout=None):
        if not self.messages:
            return SimpleNamespace(type=aiohttp.WSMsgType.CLOSED, data=None)
        return self.messages.pop(0)


def _binary(data: bytes):
    return SimpleNamespace(type=aiohttp.WSMsgType.BINARY, data=data)


def _frames(init: bytes, incoming: list, on_init=None) -> list[bytes]:
    client = EasyStreamClient(None, "", "", "", {})
    client.init = init
    client.ws = _FakeWS(incoming)

    async def run():
        return [data async for data in client.frames(on_init=on_init)]

    return asyncio.run(run())


def test_los_fragmentos_se_entregan_en_orden():
    assert _frames(_init(), [_binary(b"uno"), _binary(b"dos")]) == [b"uno", b"dos"]


def test_el_reenvio_del_inicio_no_corta_la_grabacion():
    repeated = _init(extra=_box(b"mvex", _box(b"mehd", b"\x00" * 8)))
    assert _frames(_init(), [_binary(repeated), _binary(b"tres")]) == [b"tres"]


def test_un_cambio_real_de_inicio_corta_los_fragmentos():
    changed = _init(kid=bytes(16))
    assert _frames(_init(), [_binary(changed), _binary(b"cuatro")]) == []


def test_un_cambio_de_resolucion_puede_seguir_en_otro_tramo():
    # Con `on_init` la grabación no se corta: se avisa del inicio nuevo y se sigue.
    seen: list[bytes] = []
    changed = _init(res=(468, 832))

    async def keep(data: bytes) -> None:
        seen.append(data)

    assert _frames(_init(), [_binary(changed), _binary(b"despues")], on_init=keep) == [b"despues"]
    assert seen == [changed]


def test_el_reenvio_del_inicio_no_avisa_de_un_tramo_nuevo():
    seen: list[bytes] = []
    repeated = _init(extra=_box(b"mvex", _box(b"mehd", b"\x00" * 8)))

    async def keep(data: bytes) -> None:
        seen.append(data)

    assert _frames(_init(), [_binary(repeated), _binary(b"sigue")], on_init=keep) == [b"sigue"]
    assert seen == []

def test_un_inicio_sin_moov_se_ignora():
    from platforms.easystream import has_moov
    medio = _box(b"ftyp", b"iso6")           # ftyp solo: no sirve como inicio
    assert not has_moov(medio)
    assert has_moov(_init())
    # no se entrega como fragmento ni corta la grabación
    assert _frames(_init(), [_binary(medio), _binary(b"despues")]) == [b"despues"]

def test_has_video_distingue_video_de_solo_audio():
    from core.fmp4_fix import has_video
    assert has_video(_init())
    assert not has_video(_audio_init())


def test_los_latidos_no_impiden_cerrar_una_emision_parada():
    import time

    class _KeepaliveWS:
        closed = False

        async def receive(self, timeout=None):
            return SimpleNamespace(type=aiohttp.WSMsgType.TEXT, data='{"type":"ping"}')

    client = EasyStreamClient(None, "", "", "", {}, media_timeout=0.05)
    client.init = _init()
    client.ws = _KeepaliveWS()

    async def run():
        return [data async for data in client.frames()]

    t0 = time.monotonic()
    assert asyncio.run(run()) == []
    assert time.monotonic() - t0 < 0.5
