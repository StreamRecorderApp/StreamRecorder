import asyncio
import json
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

    async def send_str(self, data):
        pass


def _binary(data: bytes):
    return SimpleNamespace(type=aiohttp.WSMsgType.BINARY, data=data)


def _text(doc: dict):
    return SimpleNamespace(type=aiohttp.WSMsgType.TEXT, data=json.dumps(doc))


def _frag(tag: bytes) -> bytes:
    """Fragmento fMP4 válido mínimo (una caja moof completa)."""
    return struct.pack(">I4s", 8 + len(tag), b"moof") + tag


def _frames(init: bytes, incoming: list, on_init=None) -> list[bytes]:
    client = EasyStreamClient(None, "", "", "", {})
    client.init = init
    client.ws = _FakeWS(incoming)

    async def run():
        return [data async for data in client.frames(on_init=on_init)]

    return asyncio.run(run())


def test_los_fragmentos_se_entregan_en_orden():
    assert _frames(_init(), [_binary(_frag(b"uno")), _binary(_frag(b"dos"))]) == [_frag(b"uno"), _frag(b"dos")]


def test_el_reenvio_del_inicio_no_corta_la_grabacion():
    repeated = _init(extra=_box(b"mvex", _box(b"mehd", b"\x00" * 8)))
    assert _frames(_init(), [_binary(repeated), _binary(_frag(b"tres"))]) == [_frag(b"tres")]


def test_un_cambio_real_de_inicio_corta_los_fragmentos():
    changed = _init(kid=bytes(16))
    assert _frames(_init(), [_binary(changed), _binary(_frag(b"cuatro"))]) == []


def test_un_cambio_de_resolucion_puede_seguir_en_otro_tramo():
    # Con `on_init` la grabación no se corta: se avisa del inicio nuevo y se sigue.
    seen: list[bytes] = []
    changed = _init(res=(468, 832))

    async def keep(data: bytes) -> None:
        seen.append(data)

    assert _frames(_init(), [_binary(changed), _binary(_frag(b"despues"))], on_init=keep) == [_frag(b"despues")]
    assert seen == [changed]


def test_el_reenvio_del_inicio_no_avisa_de_un_tramo_nuevo():
    seen: list[bytes] = []
    repeated = _init(extra=_box(b"mvex", _box(b"mehd", b"\x00" * 8)))

    async def keep(data: bytes) -> None:
        seen.append(data)

    assert _frames(_init(), [_binary(repeated), _binary(_frag(b"sigue"))], on_init=keep) == [_frag(b"sigue")]
    assert seen == []

def test_un_inicio_sin_moov_se_ignora():
    from platforms.easystream import has_moov
    medio = _box(b"ftyp", b"iso6")           # ftyp solo: no sirve como inicio
    assert not has_moov(medio)
    assert has_moov(_init())
    # no se entrega como fragmento ni corta la grabación
    assert _frames(_init(), [_binary(medio), _binary(_frag(b"despues"))]) == [_frag(b"despues")]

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


def test_binarios_vacios_o_incompletos_no_mantienen_viva_la_emision():
    import time

    class _TrickleWS:
        closed = False

        def __init__(self):
            self.n = 0

        async def receive(self, timeout=None):
            self.n += 1
            if self.n % 3 == 0:
                return _binary(b"")           # latido binario vacío
            if self.n % 3 == 1:
                return _binary(b"xx")         # datos sueltos, no un fragmento fMP4
            return _text({"type": "ping"})

    client = EasyStreamClient(None, "", "", "", {}, media_timeout=0.05)
    client.init = _init()
    client.ws = _TrickleWS()

    async def run():
        return [data async for data in client.frames()]

    t0 = time.monotonic()
    assert asyncio.run(run()) == []
    assert time.monotonic() - t0 < 0.5


def test_fragmentos_binarios_durante_la_clave_se_encolan_sin_perderse():
    import base64
    from platforms.easystream import b64url

    key_hex = "11" * 16
    payload = base64.b64encode(json.dumps({
        "keys": [{"kid": KID.hex(), "k": b64url(bytes.fromhex(key_hex))}]
    }).encode()).decode()
    frag = _frag(b"datos")

    client = EasyStreamClient(None, "", "", "", {})
    client.stream = "s"
    client.ws = _FakeWS([
        _binary(frag),
        _binary(b""),
        _text({"type": "license", "payload": payload}),
    ])

    async def run_key():
        key = await client._request_key(KID)
        client.init = _init()
        client.ws = _FakeWS([])
        frames = [data async for data in client.frames()]
        return key, frames

    key, frames = asyncio.run(run_key())
    assert key == key_hex
    assert frames == [frag]


def test_prepare_encola_fragmentos_que_llegan_antes_de_la_licencia():
    import base64
    from platforms.easystream import b64url

    key_hex = "22" * 16
    payload = base64.b64encode(json.dumps({
        "keys": [{"kid": KID.hex(), "k": b64url(bytes.fromhex(key_hex))}]
    }).encode()).decode()
    frag = _frag(b"antes")
    init = _init()

    class _WS(_FakeWS):
        def __init__(self, messages):
            super().__init__(messages)
            self.sent = []

        async def send_str(self, data):
            self.sent.append(data)

    client = EasyStreamClient(None, "", "", "", {})
    client.stream = "s"
    client.layer_confirmed = True
    client.ws = _WS([
        _binary(init),
        _binary(frag),
        _text({"type": "license", "payload": payload}),
    ])

    async def run():
        got_init, key = await client.prepare(timeout=2.0)
        client.ws = _FakeWS([])
        frames = [data async for data in client.frames()]
        return got_init, key, frames

    got_init, key, frames = asyncio.run(run())
    assert got_init == init and key == key_hex
    assert frames == [frag]


def _fake_amateurtv(tmp_path, monkeypatch, scripts):
    """Plataforma AmateurTV con EasyStream simulado y reintentos inmediatos."""
    import platforms.amateurtv as atv
    from platforms.amateurtv import AmateurTVPlatform

    pending = list(scripts)

    class _Access:
        recordable = True
        reason = ""
        media = "video"

    class _Client:
        def __init__(self, *args, **kwargs):
            self.script = pending.pop(0)

        async def connect(self, timeout=None):
            return _Access()

        async def prepare(self, timeout=None):
            return self.script["init"], None

        async def frames(self, stop_event=None, on_init=None):
            for item in self.script["frames"]:
                if item[0] == "init":
                    await on_init(item[1])
                elif item[0] == "video":
                    yield item[1]
                elif item[0] == "stop":
                    if stop_event is not None:
                        stop_event.set()
                    return
                elif item[0] == "audio_forever":
                    while True:
                        await asyncio.sleep(0.005)
                        yield item[1]

        async def close(self):
            pass

    monkeypatch.setattr(atv, "EasyStreamClient", _Client)
    monkeypatch.setattr(atv, "_retry_delay", lambda idle: 0.0)
    monkeypatch.setattr(atv, "_audio_only_grace", lambda stall: 0.05)

    plat = AmateurTVPlatform(None, {"stall_seconds": 90})

    async def viewer_ref(username):
        return "wss://edge.example", "token"

    plat._viewer_ref = viewer_ref
    return plat


def test_easystream_vuelve_al_video_tras_un_rato_solo_de_audio(tmp_path, monkeypatch):
    video_init = _init()
    audio_init = _audio_init()
    first = _frag(b"uno")
    second = _frag(b"dos")
    plat = _fake_amateurtv(tmp_path, monkeypatch, [{
        "init": video_init,
        "frames": [
            ("video", first),
            ("init", audio_init),
            ("video", _frag(b"audio-descartado")),
            ("init", video_init),
            ("video", second),
            ("stop", None),
        ],
    }])
    stop = asyncio.Event()
    session = tmp_path / "Ana-AmateurTV-test"
    asyncio.run(plat._record_easy("sub", "Ana", session, stop))
    video = session / "video"
    assert (video / "000000_init.mp4").read_bytes() == video_init
    assert (video / "000001.m4s").read_bytes() == first
    assert (video / "000002.m4s").read_bytes() == second


def test_easystream_solo_audio_no_espera_al_vigilante(tmp_path, monkeypatch, capsys):
    import time

    audio_init = _audio_init()
    audio_frag = _frag(b"audio")
    scripts = [{
        "init": _init(),
        "frames": [
            ("video", _frag(b"video")),
            ("init", audio_init),
            ("audio_forever", audio_frag),
        ],
    }]
    scripts += [{"init": audio_init, "frames": [("audio_forever", audio_frag)]}
                for _ in range(2)]
    plat = _fake_amateurtv(tmp_path, monkeypatch, scripts)
    session = tmp_path / "Ana-AmateurTV-solo-audio"
    t0 = time.monotonic()
    asyncio.run(plat._record_easy("sub", "Ana", session, asyncio.Event()))
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0  # no se queda colgada hasta el vigilante de 90 s
    assert "solo envía audio" in plat.unrecordable["ana"]
    assert "sigue solo con audio; se reintenta la conexión" in capsys.readouterr().out
