"""Tramos de una emisión que cambia de formato a mitad (AmateurTV/EasyStream)."""
import asyncio
import json
import struct

import aiohttp
from types import SimpleNamespace

from platforms import amateurtv
from platforms.easystream import Access
from platforms.amateurtv import AmateurTVPlatform, _write_parts_manifest
from core.nvenc_worker import NvencWorker

KID = bytes(range(16))


def _box(typ: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), typ) + payload


def _tkhd(track_id: int, width: int, height: int) -> bytes:
    body = b"\x00\x00\x00\x00" + b"\x00" * 8 + struct.pack(">I", track_id)
    body += b"\x00" * 4 + b"\x00" * 4 + b"\x00" * 8 + b"\x00" * 8 + b"\x00" * 36
    body += struct.pack(">II", width << 16, height << 16)
    return _box(b"tkhd", body)


def _mdhd(timescale: int) -> bytes:
    body = b"\x00\x00\x00\x00" + b"\x00" * 8 + struct.pack(">I", timescale)
    body += b"\x00" * 4 + b"\x00" * 4
    return _box(b"mdhd", body)


def _hdlr(kind: bytes) -> bytes:
    return _box(b"hdlr", b"\x00" * 8 + kind + b"\x00" * 12)


def _init(res: tuple[int, int], kid: bytes = KID) -> bytes:
    tenc = _box(b"tenc", b"\x00" + b"\x00" * 6 + kid)
    entry = _box(b"avc1", b"avcC-1" + _box(b"sinf", _box(b"schi", tenc)))
    stsd = _box(b"stsd", b"\x00\x00\x00\x00" + struct.pack(">I", 1) + entry)
    trak = _box(b"trak", _tkhd(1, *res) + _box(b"mdia", _mdhd(90000) + _hdlr(b"vide") +
                                              _box(b"minf", _box(b"stbl", stsd))))
    return _box(b"ftyp", b"iso6") + _box(b"moov", trak)


def _audio_init() -> bytes:
    """Inicio solo de audio (la cámara se apaga un rato y EasyStream manda solo el sonido)."""
    trak = _box(b"trak", _tkhd(2, 0, 0) + _box(b"mdia", _mdhd(48000) + _hdlr(b"soun")))
    return _box(b"ftyp", b"iso6") + _box(b"moov", trak)


INIT_A = _init((720, 1280))
INIT_B = _init((468, 832))
AUDIO_INIT = _audio_init()
KEY = "11" * 16


class _FakeClient:
    """Cliente EasyStream de mentira: reproduce un guion de fragmentos e inicios."""

    script: list = []

    def __init__(self, *args, **kwargs):
        self.closed = False

    async def connect(self, timeout=20):
        return Access(access="public", reason="public", media="all")

    async def prepare(self, timeout=20):
        return INIT_A, KEY

    async def close(self):
        self.closed = True

    async def _request_key(self, kid):
        return "22" * 16

    async def frames(self, stop_event=None, on_init=None):
        for item in self.script:
            if isinstance(item, tuple) and item[0] == "init":
                await on_init(item[1])
            else:
                yield item
        if stop_event is not None:
            stop_event.set()


def _record(tmp_path, monkeypatch, script):
    monkeypatch.setattr(amateurtv, "EasyStreamClient", _FakeClient)
    monkeypatch.setattr(_FakeClient, "script", script, raising=False)

    async def fake_viewer(self, username):
        return "wss://edge", "token"

    monkeypatch.setattr(AmateurTVPlatform, "_viewer_ref", fake_viewer)
    platform = AmateurTVPlatform(None, {})
    session = tmp_path / "LauGarcia-AmateurTV-2026-12-14T12_45_15+01_00"
    asyncio.run(platform._record_easy("sub", "LauGarcia", session, asyncio.Event()))
    return session / "video"


def test_el_cambio_de_formato_sigue_en_otro_tramo(tmp_path, monkeypatch):
    video = _record(tmp_path, monkeypatch,
                    [b"uno", ("init", INIT_B), b"dos", b"tres"])

    assert (video / "000000_init.mp4").read_bytes() == INIT_A
    assert (video / "000001_init.mp4").read_bytes() == INIT_B
    assert (video / "000000_key.bin").read_text() == KEY
    assert (video / "000001_key.bin").read_text() == KEY
    # Los fragmentos de cada tramo se agrupan en un fichero (~2 s); el cambio de formato
    # cierra el tramo anterior antes de abrir el nuevo.
    assert [f.name for f in sorted(video.glob("*.m4s"))] == [
        "000001.m4s", "000002.m4s"]
    assert (video / "000001.m4s").read_bytes() == b"uno"
    assert (video / "000002.m4s").read_bytes() == b"dostres"
    parts = json.loads((video / "parts.json").read_text())["parts"]
    assert [p["first"] for p in parts] == [1, 2]
    assert [p["init"] for p in parts] == ["000000_init.mp4", "000001_init.mp4"]


def test_el_inicio_por_defecto_antes_del_primer_fragmento_no_crea_tramo(tmp_path, monkeypatch):
    # El servidor manda la capa por defecto y enseguida la elegida: solo cuenta la última
    video = _record(tmp_path, monkeypatch,
                    [("init", INIT_B), b"uno", b"dos"])

    assert (video / "000000_init.mp4").read_bytes() == INIT_B
    assert not (video / "000001_init.mp4").exists()
    assert not (video / "parts.json").exists()


def test_el_manifiesto_solo_se_escribe_con_varios_tramos(tmp_path):
    video = tmp_path / "video"
    video.mkdir()
    _write_parts_manifest(video, [{"first": 1, "init": "000000_init.mp4"}])
    assert not (video / "parts.json").exists()
    _write_parts_manifest(video, [{"first": 1, "init": "000000_init.mp4"},
                                  {"first": 9, "init": "000001_init.mp4"}])
    assert json.loads((video / "parts.json").read_text())["parts"][1]["first"] == 9


def test_load_parts_ordena_y_descarta_tramos_rotos(tmp_path):
    video = tmp_path / "video"
    video.mkdir()
    (video / "000000_init.mp4").write_bytes(INIT_A)
    (video / "000001_init.mp4").write_bytes(INIT_B)
    (video / "parts.json").write_text(json.dumps({"parts": [
        {"first": 5, "init": "000001_init.mp4", "started": 20},
        {"first": 1, "init": "000000_init.mp4", "started": 10},
        {"first": 9, "init": "no-existe.mp4", "started": 30},
        {"first": 0, "init": "000001_init.mp4", "started": 40},
    ]}))

    parts = NvencWorker._load_parts(video)
    assert [p["first"] for p in parts] == [1, 5]
    assert parts[0]["init"].name == "000000_init.mp4"
    assert parts[1]["started"] == 20.0


def test_load_parts_ignora_sesiones_normales(tmp_path):
    video = tmp_path / "video"
    video.mkdir()
    (video / "000000_init.mp4").write_bytes(INIT_A)
    assert NvencWorker._load_parts(video) is None


def test_process_parts_cuenta_intento_sin_fragmentos_numerados(tmp_path):
    session = tmp_path / "Modelo-AmateurTV-2026-12-14T12_45_15+01_00"
    video = session / "video"
    video.mkdir(parents=True)
    (video / "000000_init.mp4").write_bytes(INIT_A)
    (video / "000001_init.mp4").write_bytes(INIT_B)
    (video / "parts.json").write_text(json.dumps({"parts": [
        {"first": 1, "init": "000000_init.mp4"},
        {"first": 2, "init": "000001_init.mp4"},
    ]}), encoding="utf-8")

    worker = NvencWorker({
        "paths": {
            "ffmpeg_path": "ffmpeg",
            "output_dir": str(tmp_path / "out"),
            "temp_dir": str(tmp_path / "tmp"),
        },
        "settings": {},
    })

    assert asyncio.run(worker.process_session(session, session.name)) is False
    assert (video / ".parts_attempts").read_text(encoding="utf-8") == "1"

def test_retry_delay_sube_si_no_llega_nada():
    from platforms.amateurtv import _retry_delay
    assert _retry_delay(0) == 2.0
    assert _retry_delay(1) == 2.0
    assert _retry_delay(2) == 4.0
    assert _retry_delay(5) == 8.0

def test_el_rato_solo_de_audio_se_descarta(tmp_path, monkeypatch):
    # Tras un inicio solo de audio no se guarda nada hasta que vuelve el vídeo con otro inicio
    video = _record(tmp_path, monkeypatch,
                    [b"uno", ("init", AUDIO_INIT), b"dos", b"tres", ("init", INIT_B), b"cuatro"])

    assert (video / "000000_init.mp4").read_bytes() == INIT_A
    assert (video / "000001_init.mp4").read_bytes() == INIT_B
    assert not (video / "000002_init.mp4").exists()
    assert [f.name for f in sorted(video.glob("*.m4s"))] == ["000001.m4s", "000002.m4s"]
    parts = json.loads((video / "parts.json").read_text())["parts"]
    assert [p["first"] for p in parts] == [1, 2]


def test_muchos_fragmentos_se_agrupan_en_un_fichero(tmp_path, monkeypatch):
    payloads = [bytes([65 + (i % 26)]) * 200 for i in range(30)]
    video = _record(tmp_path, monkeypatch, payloads)
    files = sorted(video.glob("*.m4s"))
    assert [f.name for f in files] == ["000001.m4s"]
    assert files[0].read_bytes() == b"".join(payloads)


def test_presupuesto_de_tiempo_encaja_antes_del_vigilante():
    from platforms.amateurtv import _easy_timeouts

    for stall in (90, 60, 45, 20):
        setup, media = _easy_timeouts(stall)
        # Peor caso: un intento con datos que se queda parado + dos reintentos vacíos.
        peor = media + 2 * (setup + media) + 4.0
        assert peor < stall, (stall, setup, media, peor)
    assert _easy_timeouts(0)[0] + _easy_timeouts(0)[1] <= 30.0


def test_error_de_red_al_conectar_se_reintenta(tmp_path, monkeypatch):
    attempts = {"n": 0}

    class Flaky(_FakeClient):
        def __init__(self, *args, **kwargs):
            self.closed = False

        async def connect(self, *args, **kwargs):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise aiohttp.ClientConnectionError("reset")
            return await super().connect()

    Flaky.script = [b"uno"]
    monkeypatch.setattr(amateurtv, "EasyStreamClient", Flaky)
    monkeypatch.setattr(amateurtv, "_retry_delay", lambda n: 0.0)

    async def fake_viewer(self, username):
        return "wss://edge", "token"

    monkeypatch.setattr(AmateurTVPlatform, "_viewer_ref", fake_viewer)
    platform = AmateurTVPlatform(None, {"stall_seconds": 90})
    session = tmp_path / "LauGarcia-AmateurTV-2026-12-14T12_45_15+01_00"
    asyncio.run(platform._record_easy("sub", "LauGarcia", session, asyncio.Event()))

    assert attempts["n"] == 2
    files = sorted((session / "video").glob("*.m4s"))
    assert [f.name for f in files] == ["000001.m4s"]
    assert files[0].read_bytes() == b"uno"


def test_viewer_ref_tolera_respuestas_mal_formadas():
    from platforms.easystream import EasyStreamError

    p = AmateurTVPlatform(None, {})

    async def bad_json(url, headers):
        return 200, {"body": ["no-es-un-dict"]}, None

    p._get_json = bad_json
    try:
        asyncio.run(p._viewer_ref("Modelo"))
    except EasyStreamError:
        pass
    else:
        raise AssertionError("debe lanzar EasyStreamError, no AttributeError")

    async def weights(url, headers):
        return 200, {"body": {"token": "t", "edges": [
            {"url": "wss://a", "weight": "no-numero"}, {"url": "wss://b", "weight": 2}
        ]}}, None

    p._get_json = weights
    assert asyncio.run(p._viewer_ref("Modelo")) == ("wss://b", "t")


def test_timeout_de_conexion_se_reintenta_y_cierra_limpio(tmp_path, monkeypatch):
    monkeypatch.setattr(amateurtv, "_easy_timeouts", lambda stall: (0.05, 0.03))
    monkeypatch.setattr(amateurtv, "_retry_delay", lambda n: 0.0)

    async def colgada(self, username):
        await asyncio.sleep(5)

    monkeypatch.setattr(AmateurTVPlatform, "_viewer_ref", colgada)
    platform = AmateurTVPlatform(None, {"stall_seconds": 90})
    session = tmp_path / "Modelo-AmateurTV-2026-12-14T12_45_15+01_00"
    asyncio.run(platform._record_easy("sub", "Modelo", session, asyncio.Event()))
    assert "no ofrece la emisión" in platform.unrecordable["modelo"]


def test_fallo_al_escribir_un_lote_se_reintenta_sin_perder_datos(tmp_path, monkeypatch):
    # Un fallo transitorio de os.replace no debe perder el lote ni crear un hueco de numeración.
    real_replace = amateurtv.os.replace
    calls = {"n": 0}

    def flaky_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("disco lleno")
        return real_replace(src, dst)

    monkeypatch.setattr(amateurtv.os, "replace", flaky_replace)
    big = b"A" * (4 * 1024 * 1024)
    video = _record(tmp_path, monkeypatch, [big, b"tail"])

    files = sorted(video.glob("*.m4s"))
    assert [f.name for f in files] == ["000001.m4s", "000002.m4s"]
    assert files[0].read_bytes() == big
    assert files[1].read_bytes() == b"tail"
    assert not list(video.glob("*.part"))
    assert calls["n"] >= 2


def test_amateurtv_easystream_conserva_motivo_hasta_grabar(monkeypatch):
    from tests.test_platforms_limits import _Resp, _UrlSession

    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(amateurtv._HostThrottle, "wait", classmethod(no_wait))
    show_url = "https://www.amateur.tv/v3/readmodel/show/Modelo/es"
    session = _UrlSession({
        show_url: _Resp(200, {
            "status": "online", "isPublic": True, "piece": "easystream",
            "easystream": {"sub": "sub1"}, "viewers": {"totalNumber": 1},
        }),
    })
    p = AmateurTVPlatform(session, {})
    reason = "En directo, pero solo se puede ver audio: no se puede grabar"
    p.unrecordable["modelo"] = reason
    assert asyncio.run(p.get_stream_url("Modelo")) == "easystream://sub1/Modelo"
    assert p.unrecordable["modelo"] == reason


def test_record_easy_limpia_motivo_al_llegar_medios(tmp_path, monkeypatch):
    monkeypatch.setattr(amateurtv, "EasyStreamClient", _FakeClient)
    monkeypatch.setattr(_FakeClient, "script", [b"uno"], raising=False)

    async def fake_viewer(self, username):
        return "wss://edge", "token"

    monkeypatch.setattr(AmateurTVPlatform, "_viewer_ref", fake_viewer)
    platform = AmateurTVPlatform(None, {})
    platform.unrecordable["laugarcia"] = "motivo viejo"
    session = tmp_path / "LauGarcia-AmateurTV-2026-12-14T12_45_15+01_00"
    asyncio.run(platform._record_easy("sub", "LauGarcia", session, asyncio.Event()))
    assert "laugarcia" not in platform.unrecordable


def test_record_easy_conserva_motivo_previo_si_no_llegan_datos(tmp_path, monkeypatch):
    class Silent(_FakeClient):
        async def frames(self, stop_event=None, on_init=None):
            if False:
                yield b""

    monkeypatch.setattr(amateurtv, "EasyStreamClient", Silent)
    monkeypatch.setattr(amateurtv, "_retry_delay", lambda n: 0.0)

    async def fake_viewer(self, username):
        return "wss://edge", "token"

    monkeypatch.setattr(AmateurTVPlatform, "_viewer_ref", fake_viewer)
    platform = AmateurTVPlatform(None, {"stall_seconds": 90})
    reason = "En directo, pero solo se puede ver audio: no se puede grabar"
    platform.unrecordable["laugarcia"] = reason
    session = tmp_path / "LauGarcia-AmateurTV-2026-12-14T12_45_15+01_00"
    asyncio.run(platform._record_easy("sub", "LauGarcia", session, asyncio.Event()))
    assert platform.unrecordable["laugarcia"] == reason


def test_init_and_key_respeta_key_null_explicita_en_parts_json(tmp_path):
    import web_panel as wp
    v = tmp_path / "video"
    v.mkdir()
    (v / "000000_init.mp4").write_bytes(INIT_A)
    (v / "000000_key.bin").write_text(KEY)
    (v / "000001_init.mp4").write_bytes(INIT_B)
    (v / "parts.json").write_text(json.dumps({"parts": [
        {"first": 1, "init": "000000_init.mp4", "key": "000000_key.bin"},
        {"first": 5, "init": "000001_init.mp4", "key": None},
    ]}))
    init, key = wp._init_and_key_for_segment(v, v / "000006.m4s")
    assert init.name == "000001_init.mp4"
    assert key is None  # el tramo nuevo va sin cifrar: no hereda 000000_key.bin

    init, key = wp._init_and_key_for_segment(v, v / "000002.m4s")
    assert init.name == "000000_init.mp4"
    assert key == v / "000000_key.bin"

    # Manifiesto antiguo sin campo key: se mantiene el comportamiento clásico.
    (v / "parts.json").write_text(json.dumps({"parts": [
        {"first": 1, "init": "000001_init.mp4"},
    ]}))
    _init, key = wp._init_and_key_for_segment(v, v / "000006.m4s")
    assert key == v / "000000_key.bin"


def test_api_easy_part_key_file_respeta_key_null_explicita(tmp_path):
    import api
    v = tmp_path / "video"
    v.mkdir()
    (v / "000000_init.mp4").write_bytes(INIT_A)
    (v / "000000_key.bin").write_text(KEY)
    (v / "000001_init.mp4").write_bytes(INIT_B)
    (v / "parts.json").write_text(json.dumps({"parts": [
        {"first": 1, "init": "000000_init.mp4", "key": "000000_key.bin"},
        {"first": 5, "init": "000001_init.mp4", "key": None},
    ]}))
    assert api._easy_part_key_file(v, 0) == v / "000000_key.bin"
    assert api._easy_part_key_file(v, 1) is None
    assert api._easy_part_key_file(v, 7) == v / "000000_key.bin"  # sin entrada: legado

    # Un key con nombre explícito se usa tal cual, aunque exista el default anterior.
    (v / "000001_key.bin").write_text("22" * 16)
    (v / "parts.json").write_text(json.dumps({"parts": [
        {"first": 1, "init": "000001_init.mp4", "key": "000001_key.bin"},
    ]}))
    assert api._easy_part_key_file(v, 1) == v / "000001_key.bin"
