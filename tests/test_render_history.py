"""Historial de renders guardado entre reinicios del motor."""
import asyncio
import json

from core.session_manager import SessionManager


def _manager() -> SessionManager:
    return SessionManager(asyncio.Queue())


def test_render_history_survives_a_restart(tmp_path):
    first = _manager()
    first.render_history.appendleft({"name": "a.mp4", "ok": True, "finished": "10:00", "path": "C:/videos/a.mp4"})
    first.render_history.appendleft({"name": "b.mp4", "ok": False, "finished": "10:05", "path": None})
    path = tmp_path / ".render_history.json"
    first.save_render_history(path)

    second = _manager()
    second.load_render_history(path)
    assert list(second.render_history) == list(first.render_history)
    # El más reciente sigue primero
    assert second.render_history[0]["name"] == "b.mp4"


def test_record_merge_updates_the_video_row_and_removes_pieces(tmp_path):
    mgr = _manager()
    first = tmp_path / "a.mp4"
    second = tmp_path / "b.mp4"
    first.write_bytes(b"x")
    second.write_bytes(b"x")
    mgr.render_history.appendleft({"name": "b.mp4", "ok": True, "video_secs": 10,
                                   "render_secs": 1, "finished": "10:00", "codec": "h264",
                                   "size_mb": 1, "path": str(second)})
    mgr.render_history.appendleft({"name": "a.mp4", "ok": True, "video_secs": 20,
                                   "render_secs": 1, "finished": "10:01", "codec": "h264",
                                   "size_mb": 2, "path": str(first)})
    mgr.render_history.appendleft({"name": "other.mp4", "ok": True, "video_secs": 30,
                                   "render_secs": 1, "finished": "10:02", "codec": "h264",
                                   "size_mb": 3, "path": str(tmp_path / "other.mp4")})

    mgr.record_merge(first, [first, second], 30.0, size_mb=2.5,
                     path=tmp_path / ".render_history.json")

    items = list(mgr.render_history)
    assert [i["name"] for i in items] == ["a.mp4", "other.mp4"]
    assert items[0]["parts"] == 2
    assert items[0]["video_secs"] == 30.0
    assert items[0]["size_mb"] == 2.5
    saved = tmp_path / ".render_history.json"
    assert saved.exists() and '"parts": 2' in saved.read_text(encoding="utf-8")


def test_add_render_entry_no_repite_misma_sesion_y_resultado():
    mgr = _manager()
    for minute in range(3):
        mgr.add_render_entry({
            "name": "sorpresa_x-Stripchat-2026-12-31T04_22_34+01_00",
            "ok": False,
            "finished": f"15:0{minute}",
            "path": None,
        })
    assert len(mgr.render_history) == 1
    assert mgr.render_history[0]["finished"] == "15:02"

    mgr.add_render_entry({
        "name": "sorpresa_x-Stripchat-2026-12-31T04_22_34+01_00",
        "ok": True,
        "finished": "15:05",
        "path": "C:/videos/x.mp4",
    })
    assert len(mgr.render_history) == 2
    assert mgr.render_history[0]["ok"] is True


def test_load_deduplica_filas_identicas(tmp_path):
    path = tmp_path / ".render_history.json"
    path.write_text(json.dumps([
        {"name": "sorpresa_x-Stripchat-2026-12-31T04_22_34+01_00", "ok": False, "finished": "15:33"},
        {"name": "sorpresa_x-Stripchat-2026-12-31T04_22_34+01_00", "ok": False, "finished": "15:32"},
        {"name": "otra-Stripchat-2026-12-31T04_22_34+01_00", "ok": False, "finished": "15:31"},
    ]), encoding="utf-8")
    mgr = _manager()
    mgr.load_render_history(path)
    assert [i["finished"] for i in mgr.render_history] == ["15:33", "15:31"]


def test_load_deduplica_antes_de_recortar_y_conserva_fila_legitima(tmp_path):
    path = tmp_path / ".render_history.json"
    repeated = {"name": "sorpresa-Stripchat-2026-12-31T04_22_34+01_00", "ok": False}
    good = {"name": "buena-Chaturbate-2026-12-31T04_22_34+01_00", "ok": True}
    rows = [dict(repeated, finished=f"15:{i:02d}") for i in range(25)] + [
        dict(good, finished="14:59")
    ]
    path.write_text(json.dumps(rows), encoding="utf-8")
    mgr = _manager()
    mgr.load_render_history(path)
    assert [i["name"] for i in mgr.render_history] == [repeated["name"], good["name"]]
    assert mgr.render_history[1]["ok"] is True


def test_broken_history_is_ignored(tmp_path):
    path = tmp_path / ".render_history.json"
    path.write_text("{esto no es json", encoding="utf-8")
    mgr = _manager()
    mgr.load_render_history(path)
    assert list(mgr.render_history) == []
    # Un archivo que no es una lista tampoco rompe nada
    path.write_text('{"x": 1}', encoding="utf-8")
    mgr.load_render_history(path)
    assert list(mgr.render_history) == []
