"""Tramos de una emisión que cambia de formato a mitad (AmateurTV/EasyStream)."""
import asyncio
import json
import struct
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

    async def connect(self):
        return Access(access="public", reason="public", media="all")

    async def prepare(self):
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
