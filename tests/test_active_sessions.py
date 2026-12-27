import asyncio
import json
import os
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
