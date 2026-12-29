import asyncio
import json
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

import web_panel as wp
from core.config_manager import ConfigManager
from web_panel import apply_settings_mapping


class _RunningTask:
    def done(self) -> bool:
        return False


def _session(root, name: str):
    sdir = root / name
    (sdir / "video").mkdir(parents=True)
    (sdir / "video" / "000001.ts").write_bytes(b"x" * 128)
    return sdir


def test_las_sesiones_de_la_carpeta_temporal_anterior_siguen_visibles(tmp_path):
    """Al cambiar temp_dir con grabaciones abiertas, no deben desaparecer del panel."""
    old_root = tmp_path / "temporales_viejos"
    new_root = tmp_path / "temporales_nuevos"
    old_dir = _session(old_root, "Modelo-Chaturbate-2026-12-17T22_00_00+01_00")
    new_dir = _session(new_root, "Otra-Stripchat-2026-12-17T22_05_00+01_00")
    mgr = SimpleNamespace(
        active_sessions={"chaturbate::modelo": _RunningTask(), "stripchat::otra": _RunningTask()},
        session_dirs={
            "chaturbate::modelo": str(old_dir),
            "stripchat::otra": str(new_dir),
        },
    )

    rows = wp._collect_active_sessions(new_root, mgr)

    assert {r["name"] for r in rows} == {old_dir.name, new_dir.name}
    assert {r["dir"] for r in rows} == {str(old_dir), str(new_dir)}


def test_sin_sesiones_abiertas_no_lista_carpetas_viejas(tmp_path):
    old_root = tmp_path / "temporales_viejos"
    _session(old_root, "Modelo-Chaturbate-2026-12-17T22_00_00+01_00")
    mgr = SimpleNamespace(active_sessions={}, session_dirs={})

    assert wp._collect_active_sessions(old_root, mgr) == []


def test_activas_incluyen_resolucion_real_de_la_grabacion(tmp_path, monkeypatch):
    root = tmp_path / "temp"
    sdir = _session(root, "Modelo-Chaturbate-2026-12-17T22_00_00+01_00")
    probe = sdir / "video" / "000000_init.mp4"
    probe.write_bytes(b"init")
    mgr = SimpleNamespace(
        active_sessions={"chaturbate::modelo": _RunningTask()},
        session_dirs={"chaturbate::modelo": str(sdir)},
    )
    seen = []
    monkeypatch.setattr(wp, "_RESOLUTION_CACHE", {})
    monkeypatch.setattr(wp, "_probe_video_resolution",
                        lambda ffprobe, media: seen.append(media) or "1080p")

    rows = wp._collect_active_sessions(root, mgr, ffprobe_bin="ffprobe")

    assert rows[0]["resolution"] == "1080p"
    assert seen == [probe]


def test_resolucion_se_lee_de_ffprobe_y_se_cachea(tmp_path, monkeypatch):
    sdir = tmp_path / "Sesion"
    (sdir / "video").mkdir(parents=True)
    (sdir / "video" / "000001.ts").write_bytes(b"ts")
    monkeypatch.setattr(wp, "_RESOLUTION_CACHE", {})
    calls = []
    monkeypatch.setattr(wp, "_probe_video_resolution",
                        lambda ffprobe, media: calls.append(str(media)) or "720p")

    assert wp._session_resolution("ffprobe", sdir) == "720p"
    assert wp._session_resolution("ffprobe", sdir) == "720p"
    assert len(calls) == 1


def test_probe_video_resolution_parsea_ffprobe(monkeypatch):
    class _Res:
        returncode = 0
        stdout = '{"streams":[{"width":1920,"height":1080}]}'
    monkeypatch.setattr(wp.subprocess, "run", lambda *a, **k: _Res())
    assert wp._probe_video_resolution("ffprobe", Path("x.mp4")) == "1080p"

    class _Vertical:
        returncode = 0
        stdout = '{"streams":[{"width":1080,"height":1920}]}'
    monkeypatch.setattr(wp.subprocess, "run", lambda *a, **k: _Vertical())
    assert wp._probe_video_resolution("ffprobe", Path("x.mp4")) == "1920p"

    class _StripchatVertical:
        returncode = 0
        stdout = '{"streams":[{"width":720,"height":960}]}'
    monkeypatch.setattr(wp.subprocess, "run", lambda *a, **k: _StripchatVertical())
    assert wp._probe_video_resolution("ffprobe", Path("x.mp4")) == "960p"

    class _Empty:
        returncode = 1
        stdout = ""
    monkeypatch.setattr(wp.subprocess, "run", lambda *a, **k: _Empty())
    assert wp._probe_video_resolution("ffprobe", Path("x.mp4")) is None


def test_history_rel_path_sin_exists_no_toca_disco(tmp_path, monkeypatch):
    monkeypatch.setattr(wp, "_OUTPUT_DIR_FOR_HISTORY", [tmp_path])
    video = tmp_path / "sub" / "video.mp4"
    monkeypatch.setattr(Path, "exists",
                        lambda _self: (_ for _ in ()).throw(AssertionError("tocó disco")))
    assert wp._history_rel_path(str(video), check_exists=False) == "sub/video.mp4"


def test_probe_video_resolution_timeout_no_propaga(monkeypatch):
    def _timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout", 8))
    monkeypatch.setattr(wp.subprocess, "run", _timeout)
    assert wp._probe_video_resolution("ffprobe", Path("000000_init.mp4")) is None


def test_session_resolution_timeout_se_cachea_como_none(tmp_path, monkeypatch):
    sdir = tmp_path / "Sesion-Stripchat"
    (sdir / "video").mkdir(parents=True)
    (sdir / "video" / "000000_init.mp4").write_bytes(b"init no parseable")
    monkeypatch.setattr(wp, "_RESOLUTION_CACHE", {})
    calls = []

    def _timeout(ffprobe, media):
        calls.append(str(media))
        raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=8)

    monkeypatch.setattr(wp, "_probe_video_resolution", _timeout)

    assert wp._session_resolution("ffprobe", sdir) is None
    assert wp._session_resolution("ffprobe", sdir) is None
    assert len(calls) == 1


def test_resolucion_de_init_fmp4_no_lanza_ffprobe(tmp_path, monkeypatch):
    sdir = tmp_path / "Vertical-Stripchat"
    vdir = sdir / "video"
    vdir.mkdir(parents=True)
    init_file = vdir / "000000_init.mp4"
    init_file.write_bytes(b"init")
    monkeypatch.setattr(wp, "_RESOLUTION_CACHE", {})
    seen = []
    monkeypatch.setattr(wp, "init_resolution", lambda data: (720, 960))
    monkeypatch.setattr(wp, "_probe_video_resolution",
                        lambda ffprobe, media: seen.append(media) or "MAL")

    assert wp._session_resolution("ffprobe", sdir) == "960p"
    assert seen == []


def test_sesion_sin_segmentos_no_cachea_none(tmp_path, monkeypatch):
    """Justo al abrir una grabación aún no hay segmentos: el None no debe cachearse,
    o el panel/visor se queda sin resolución hasta que caduque el TTL."""
    sdir = tmp_path / "Sesion-Stripchat"
    (sdir / "video").mkdir(parents=True)
    monkeypatch.setattr(wp, "_RESOLUTION_CACHE", {})
    monkeypatch.setattr(wp, "_probe_video_resolution", lambda ffprobe, media: "720p")

    assert wp._session_resolution("ffprobe", sdir) is None
    assert wp._session_resolution("ffprobe", sdir) is None

    # Llega el primer segmento: debe verlo sin esperar al TTL de la caché
    (sdir / "video" / "000001.ts").write_bytes(b"ts")
    assert wp._session_resolution("ffprobe", sdir) == "720p"


def test_sesion_sin_segmentos_no_bloquea_el_init_posterior(tmp_path, monkeypatch):
    """Con el init ya presente pero sin segmento aún, tampoco debe cachearse el resultado."""
    sdir = tmp_path / "Sesion-Stripchat"
    (sdir / "video").mkdir(parents=True)
    (sdir / "video" / "000000_init.mp4").write_bytes(b"init")
    monkeypatch.setattr(wp, "_RESOLUTION_CACHE", {})
    monkeypatch.setattr(wp, "init_resolution", lambda data: (720, 960))

    assert wp._session_resolution("ffprobe", sdir) == "960p"
    assert wp._session_resolution("ffprobe", sdir) == "960p"


def test_activas_muestran_segmentos_con_etiquetas_claras(tmp_path):
    root = tmp_path / "temp"
    sdir = _session(root, "Modelo-Chaturbate-2026-12-17T22_00_00+01_00")
    (sdir / "audio").mkdir()
    (sdir / "audio" / "000001.m4s").write_bytes(b"a")
    mgr = SimpleNamespace(
        active_sessions={"chaturbate::modelo": _RunningTask()},
        session_dirs={"chaturbate::modelo": str(sdir)},
    )

    rows = wp._collect_active_sessions(root, mgr)

    assert rows[0]["media"] == "Vídeo 1 · Audio 1"
    assert wp._segment_summary(167, 0) == "Vídeo 167"


def test_cambiar_temp_dir_conserva_las_uniones_pendientes(tmp_path):
    cm = ConfigManager(tmp_path / "config.yaml")
    old = tmp_path / "temp_viejo"
    new = tmp_path / "temp_nuevo"
    old.mkdir()
    new.mkdir()
    (old / ".render_candidates.json").write_text(json.dumps([
        {"path": "H:\\grab\\a.mp4", "model": "chaturbate::a", "start": 1.0},
    ]), encoding="utf-8")
    (new / ".render_candidates.json").write_text(json.dumps([
        {"path": "H:\\grab\\b.mp4", "model": "stripchat::b", "start": 2.0},
    ]), encoding="utf-8")
    cm.data["paths"]["temp_dir"] = str(old)
    cm.data["paths"]["output_dir"] = str(tmp_path / "out")
    cm.save()

    apply_settings_mapping(cm, {"temp_dir": str(new)}, manage_autostart=False)

    items = json.loads((new / ".render_candidates.json").read_text(encoding="utf-8"))
    assert {i["path"] for i in items} == {"H:\\grab\\a.mp4", "H:\\grab\\b.mp4"}
    assert cm.data["paths"]["temp_dir"] == str(new)
    assert cm.data["paths"]["previous_temp_dirs"] == [str(old)]


def _old_session(root, name):
    sdir = root / name
    v = sdir / "video"
    v.mkdir(parents=True)
    seg = v / "000001.ts"
    seg.write_bytes(b"x" * 2048)
    old = time.time() - 120
    os.utime(seg, (old, old))
    return sdir


def test_recupera_temporales_de_la_carpeta_anterior(tmp_path):
    cm = ConfigManager(tmp_path / "config.yaml")
    cur = tmp_path / "actual"
    old = tmp_path / "anterior"
    cur.mkdir()
    old.mkdir()
    cm.data["paths"]["temp_dir"] = str(cur)
    cm.data["paths"]["output_dir"] = str(tmp_path / "out")
    cm.data["paths"]["previous_temp_dirs"] = [str(old)]
    cm.save()
    old_dir = _old_session(old, "Modelo-Chaturbate-2026-12-17T21_00_00+01_00")
    cur_dir = _old_session(cur, "Otra-Stripchat-2026-12-17T21_05_00+01_00")
    mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    q = asyncio.Queue()

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, mgr, q, idle_seconds=5.0))

    assert set(added) == {old_dir.name, cur_dir.name}
    queued = set()
    while not q.empty():
        queued.add(str(q.get_nowait()[0]))
    assert queued == {str(old_dir), str(cur_dir)}


def test_elimina_temporal_huerfano_que_ya_tiene_video_final(tmp_path):
    cm = ConfigManager(tmp_path / "config.yaml")
    cur = tmp_path / "actual"
    cur.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    cm.data["paths"]["temp_dir"] = str(cur)
    cm.data["paths"]["output_dir"] = str(out)
    cm.save()
    sdir = _old_session(cur, "Modelo-Chaturbate-2026-12-17T21_00_00+01_00")
    folder = out / "Modelo"
    folder.mkdir()
    (folder / f"{sdir.name}.mp4").write_bytes(b"video")
    mgr = SimpleNamespace(active_sessions={}, session_dirs={}, render_progress={})
    q = asyncio.Queue()

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, mgr, q, idle_seconds=5.0))

    assert added == []
    assert not sdir.exists()


def test_recupera_la_antigua_aunque_el_modelo_este_grabando_de_nuevo(tmp_path):
    cm = ConfigManager(tmp_path / "config.yaml")
    cur = tmp_path / "actual"
    old = tmp_path / "anterior"
    cur.mkdir()
    old.mkdir()
    cm.data["paths"]["temp_dir"] = str(cur)
    cm.data["paths"]["output_dir"] = str(tmp_path / "out")
    cm.data["paths"]["previous_temp_dirs"] = [str(old)]
    cm.save()
    active_dir = _old_session(cur, "modelo-Chaturbate-2026-12-17T22_30_00+01_00")
    legacy_dir = _old_session(old, "modelo-Chaturbate-2026-12-17T21_00_00+01_00")
    mgr = SimpleNamespace(
        active_sessions={"chaturbate::modelo": _RunningTask()},
        session_dirs={"chaturbate::modelo": str(active_dir)},
        render_progress={},
    )
    q = asyncio.Queue()

    added = asyncio.run(wp.recover_orphan_temp_sessions(cm, mgr, q, idle_seconds=5.0))

    assert added == [legacy_dir.name]


def test_scan_segment_dir_fast_limita_recientes_y_separa_inits(tmp_path):
    vdir = tmp_path / "video"
    vdir.mkdir()
    (vdir / "000000_init.mp4").write_bytes(b"init")
    for i in range(1, 150):
        (vdir / f"{i:06d}.mp4").write_bytes(b"x")
    (vdir / "notes.txt").write_text("ignore", encoding="utf-8")

    segs, inits = wp._scan_segment_dir_fast(vdir, keep=5)

    assert [p.name for p in inits] == ["000000_init.mp4"]
    assert [p.name for p in segs] == [
        "000145.mp4", "000146.mp4", "000147.mp4", "000148.mp4", "000149.mp4",
    ]
    assert wp._scan_segment_dir_fast(tmp_path / "missing") == ([], [])


def test_miniatura_reciente_no_ocupa_el_turno_para_siempre(tmp_path, monkeypatch):
    """Una miniatura ya fresca debe marcar intento para dejar pasar a las demás sesiones."""
    thumbs = tmp_path / ".thumbs"
    thumbs.mkdir()
    name_a = "Alfa-Chaturbate-2026-12-27T22_00_00+01_00"
    name_b = "Beta-Chaturbate-2026-12-27T22_00_00+01_00"
    (thumbs / f"{name_a}.jpg").write_bytes(b"jpg")
    calls = []

    async def fake_ensure(*args, **kwargs):
        calls.append(args[1])
        return None

    monkeypatch.setattr(wp, "_ensure_session_thumb", fake_ensure)
    monkeypatch.setattr(wp, "_THUMB_ATTEMPTS", {})
    monkeypatch.setattr(wp, "_THUMB_TASKS", {})

    async def run():
        wp.schedule_session_thumb(tmp_path, name_a, "ffmpeg")
        await asyncio.sleep(0.05)
        wp.schedule_session_thumb(tmp_path, name_a, "ffmpeg")
        wp.schedule_session_thumb(tmp_path, name_b, "ffmpeg")
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert name_a in wp._THUMB_ATTEMPTS
    assert calls == [name_b]


def test_miniatura_fmp4_usa_ultimo_segmento_y_ultimo_fotograma(tmp_path, monkeypatch):
    vdir = tmp_path / "video"
    vdir.mkdir()
    (vdir / "000000_init.mp4").write_bytes(b"INIT")
    for i in range(1, 6):
        (vdir / f"{i:06d}.mp4").write_bytes(f"SEG{i}".encode())
    out_jpg = tmp_path / ".thumbs" / "Sesion.jpg"
    seen = {}

    class _Res:
        returncode = 0

    def fake_run(cmd, capture_output=False, timeout=None):
        src = Path(cmd[cmd.index("-i") + 1])
        seen["source"] = src.read_bytes()
        seen["cmd"] = cmd
        Path(cmd[-1]).write_bytes(b"jpg")
        return _Res()

    monkeypatch.setattr(wp.subprocess, "run", fake_run)

    assert wp._extract_frame_sync("ffmpeg", vdir, out_jpg) is True
    assert seen["source"] == b"INITSEG5"
    assert "-update" in seen["cmd"] and "1" in seen["cmd"]
    assert out_jpg.exists()
