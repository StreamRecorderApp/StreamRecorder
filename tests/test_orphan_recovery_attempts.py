"""Recuperación de temporales huérfanos: descarte de sesiones no unibles y tope de intentos."""
import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import main
import web_panel as wp
from core.config_manager import ConfigManager
from core.nvenc_worker import NvencWorker
from core.session_manager import SessionManager


def _config(tmp_path):
    cm = ConfigManager(tmp_path / "config.yaml")
    cur = tmp_path / "temp"
    cur.mkdir()
    cm.data["paths"]["temp_dir"] = str(cur)
    cm.data["paths"]["output_dir"] = str(tmp_path / "out")
    cm.save()
    return cm, cur


def _old_fmp4_session(root, name, *, init=True):
    sdir = root / name
    v = sdir / "video"
    v.mkdir(parents=True)
    if init:
        (v / "000000_init.mp4").write_bytes(
            b"\x00\x00\x00\x0cftypiso6" + b"\x00\x00\x00\x14moov" + b"\x00" * 12
        )
    seg = v / "000001.mp4"
    seg.write_bytes(b"\x00\x00\x00\x10sidx" + b"\x00" * 2048)
    old = time.time() - 120
    for f in v.iterdir():
        os.utime(f, (old, old))
    return sdir


def _drain(queue):
    items = []
    while not queue.empty():
        items.append(queue.get_nowait())
    return items


class _FailingWorker:
    codec = "h264"

    def __init__(self, tmp_path, exc=None):
        self.tmp_path = tmp_path
        self.exc = exc

    def output_path_for(self, formatted_name):
        return self.tmp_path / "out" / f"{formatted_name}.mp4"

    async def process_session(self, session_dir, formatted_name, on_progress=None):
        if self.exc is not None:
            raise self.exc
        return False


class _FalseThenOutputErrorWorker(_FailingWorker):
    def output_path_for(self, formatted_name):
        raise OSError(21, "El dispositivo no está listo")


def _run_consumer(worker, sdir, name, mgr):
    async def run():
        queue = asyncio.Queue()
        queue.put_nowait((sdir, name))
        stop = asyncio.Event()
        stop.set()
        await asyncio.wait_for(
            main.nvenc_consumer(worker, queue, stop, session_mgr=mgr), timeout=5.0
        )

    return run()


def _run_failing_consumer(tmp_path, sdir, name, mgr):
    return _run_consumer(_FailingWorker(tmp_path), sdir, name, mgr)


def test_sin_init_ni_moov_no_se_encola_y_se_descarta(tmp_path):
    cm, cur = _config(tmp_path)
    name = "sorpresa_x-Stripchat-2026-12-31T04_22_34+01_00"
    sdir = _old_fmp4_session(cur, name, init=False)
    mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, mgr, queue, idle_seconds=5.0))

    assert added == []
    assert queue.empty()
    assert not sdir.exists()


def test_temporal_fmp4_con_init_y_segmentos_sigue_recuperandose(tmp_path):
    cm, cur = _config(tmp_path)
    name = "Modelo-Stripchat-2026-12-31T05_00_00+01_00"
    sdir = _old_fmp4_session(cur, name)
    mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, mgr, queue, idle_seconds=5.0))

    assert added == [name]
    items = _drain(queue)
    assert len(items) == 1
    assert items[0][0] == sdir and items[0][1] == name


def test_temporal_con_moov_tras_free_grande_se_recupera(tmp_path):
    cm, cur = _config(tmp_path)
    name = "Modelo-Stripchat-2026-12-31T05_40_00+01_00"
    sdir = _old_fmp4_session(cur, name)
    v = sdir / "video"
    # init fMP4 válido: ftyp (16) + free de 8 KB (0x2010) + moov en el offset 8224
    ftyp = b"\x00\x00\x00\x10ftypiso6" + b"\x00\x00\x00\x00"
    free = b"\x00\x00\x20\x10free" + b"\x00" * 0x2008
    moov = b"\x00\x00\x00\x14moov" + b"\x00" * 12
    (v / "000000_init.mp4").write_bytes(ftyp + free + moov)
    old = time.time() - 120
    for f in v.iterdir():
        os.utime(f, (old, old))
    mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, mgr, queue, idle_seconds=5.0))

    assert added == [name]
    items = _drain(queue)
    assert len(items) == 1
    assert items[0] == (sdir, name)


def test_sesion_con_parts_json_conserva_su_propio_tope(tmp_path):
    cm, cur = _config(tmp_path)
    name = "Modelo-AmateurTV-2026-12-31T05_02_00+01_00"
    sdir = _old_fmp4_session(cur, name, init=False)
    v = sdir / "video"
    (v / "000000_init.mp4").write_bytes(b"sin-moov-en-cabecera")
    (v / "000001.m4s").write_bytes(b"\x00" * 512)
    (v / "parts.json").write_text(json.dumps({"parts": [
        {"first": 1, "init": "000000_init.mp4"},
        {"first": 2, "init": "000001_init.mp4"},
    ]}), encoding="utf-8")
    (sdir / ".render_attempts").write_text("99", encoding="utf-8")
    old = time.time() - 120
    for f in v.iterdir():
        os.utime(f, (old, old))
    mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, mgr, queue, idle_seconds=5.0))

    assert added == [name]


def test_tope_de_intentos_descarta_sesion_que_falla_siempre(tmp_path):
    cm, cur = _config(tmp_path)
    name = "Modelo-Stripchat-2026-12-31T05_05_00+01_00"
    sdir = _old_fmp4_session(cur, name)
    mgr = SessionManager(asyncio.Queue())
    mgr.save_render_history = lambda *a, **k: None
    fake_mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()
    attempts = []

    for _ in range(3):
        added = asyncio.run(wp.recover_orphan_temp_sessions(cm, fake_mgr, queue, idle_seconds=5.0))
        assert added == [name]
        items = _drain(queue)
        assert len(items) == 1
        sdir_in_queue, queued_name = items[0]
        wp.forget_orphan_dir(sdir_in_queue)
        asyncio.run(_run_failing_consumer(tmp_path, sdir_in_queue, queued_name, mgr))
        attempts.append(int((sdir / ".render_attempts").read_text(encoding="utf-8")))

    assert attempts == [1, 2, 3]
    failed_rows = [r for r in mgr.render_history if r.get("name") == name and not r.get("ok")]
    assert len(failed_rows) == 1

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, fake_mgr, queue, idle_seconds=5.0))
    assert added == []
    assert queue.empty()
    assert not sdir.exists()
    discarded = cur / "Descartados" / name
    assert discarded.is_dir()
    assert (discarded / "video" / "000001.mp4").read_bytes().endswith(b"\x00" * 2048)


@pytest.mark.parametrize(
    "exc",
    [
        OSError(21, "El dispositivo no está listo (unidad de salida desconectada)"),
        FileNotFoundError(2, "No se encuentra el archivo especificado (ffmpeg)"),
    ],
    ids=["unidad_desconectada", "ffmpeg_ausente"],
)
def test_fallo_de_entorno_no_quema_intentos_ni_borra_la_sesion(tmp_path, exc):
    cm, cur = _config(tmp_path)
    name = "Modelo-Stripchat-2026-12-31T05_30_00+01_00"
    sdir = _old_fmp4_session(cur, name)
    mgr = SessionManager(asyncio.Queue())
    mgr.save_render_history = lambda *a, **k: None
    fake_mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()

    for _ in range(4):
        added = asyncio.run(wp.recover_orphan_temp_sessions(cm, fake_mgr, queue, idle_seconds=5.0))
        assert added == [name]
        items = _drain(queue)
        assert len(items) == 1
        wp.forget_orphan_dir(items[0][0])
        asyncio.run(_run_consumer(_FailingWorker(tmp_path, exc=exc), items[0][0], items[0][1], mgr))

    assert sdir.exists()
    assert (sdir / "video" / "000001.mp4").read_bytes().endswith(b"\x00" * 2048)
    assert wp.read_render_attempts(sdir) == 0
    assert not (cur / "Descartados").exists()


def test_una_pasada_con_false_y_excepcion_posterior_cuenta_un_solo_intento(tmp_path):
    cm, cur = _config(tmp_path)
    name = "Modelo-Stripchat-2026-12-31T05_35_00+01_00"
    sdir = _old_fmp4_session(cur, name)
    mgr = SessionManager(asyncio.Queue())
    mgr.save_render_history = lambda *a, **k: None

    asyncio.run(_run_consumer(_FalseThenOutputErrorWorker(tmp_path), sdir, name, mgr))

    assert wp.read_render_attempts(sdir) == 1


@pytest.mark.parametrize("kind", ["init_vacio", "json_corrupto"])
def test_parts_json_inservible_no_se_reencola_en_bucle(tmp_path, kind):
    cm, cur = _config(tmp_path)
    name = "Modelo-AmateurTV-2026-12-31T05_10_00+01_00"
    sdir = _old_fmp4_session(cur, name)
    v = sdir / "video"
    if kind == "init_vacio":
        (v / "000001_init.mp4").write_bytes(b"")
        (v / "000001.m4s").write_bytes(b"\x00" * 512)
        (v / "parts.json").write_text(json.dumps({"parts": [
            {"first": 1, "init": "000000_init.mp4"},
            {"first": 2, "init": "000001_init.mp4"},
        ]}), encoding="utf-8")
    else:
        (v / "parts.json").write_text('{"parts": [{}', encoding="utf-8")
    old = time.time() - 120
    for f in v.iterdir():
        os.utime(f, (old, old))

    mgr = SessionManager(asyncio.Queue())
    mgr.save_render_history = lambda *a, **k: None
    fake_mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()
    attempts = []

    for _ in range(3):
        added = asyncio.run(wp.recover_orphan_temp_sessions(cm, fake_mgr, queue, idle_seconds=5.0))
        assert added == [name]
        items = _drain(queue)
        assert len(items) == 1
        wp.forget_orphan_dir(items[0][0])
        asyncio.run(_run_failing_consumer(tmp_path, items[0][0], items[0][1], mgr))
        attempts.append(int((v / ".parts_attempts").read_text(encoding="utf-8")))

    assert attempts == [1, 2, 3]
    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, fake_mgr, queue, idle_seconds=5.0))
    assert added == []
    assert queue.empty()
    assert not sdir.exists()


def test_parts_valido_sin_fragmentos_cuenta_intentos_y_descarta(tmp_path):
    cm, cur = _config(tmp_path)
    name = "Modelo-AmateurTV-2026-12-31T05_20_00+01_00"
    sdir = cur / name
    v = sdir / "video"
    v.mkdir(parents=True)
    (v / "000000_init.mp4").write_bytes(b"init-a")
    (v / "000001_init.mp4").write_bytes(b"init-b")
    # Un segmento no numerado mantiene la sesión como recuperable, pero sin tramos renderizables.
    (v / "extra.ts").write_bytes(b"\x00" * 64)
    (v / "parts.json").write_text(json.dumps({"parts": [
        {"first": 1, "init": "000000_init.mp4"},
        {"first": 2, "init": "000001_init.mp4"},
    ]}), encoding="utf-8")
    old = time.time() - 120
    for f in v.iterdir():
        os.utime(f, (old, old))

    worker = NvencWorker({
        "paths": {
            "ffmpeg_path": "ffmpeg",
            "output_dir": str(tmp_path / "out"),
            "temp_dir": str(cur),
        },
        "settings": {},
    })
    mgr = SessionManager(asyncio.Queue())
    mgr.save_render_history = lambda *a, **k: None
    fake_mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    queue = asyncio.Queue()
    attempts = []

    for _ in range(3):
        added = asyncio.run(wp.recover_orphan_temp_sessions(cm, fake_mgr, queue, idle_seconds=5.0))
        assert added == [name]
        items = _drain(queue)
        assert len(items) == 1
        wp.forget_orphan_dir(items[0][0])
        asyncio.run(_run_consumer(worker, items[0][0], items[0][1], mgr))
        attempts.append(int((v / ".parts_attempts").read_text(encoding="utf-8")))

    assert attempts == [1, 2, 3]
    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, fake_mgr, queue, idle_seconds=5.0))
    assert added == []
    assert queue.empty()
    assert not sdir.exists()
