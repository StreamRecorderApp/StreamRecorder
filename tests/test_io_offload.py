"""Escaneos de disco pesados que se mueven a hilos para no bloquear el motor."""
from pathlib import Path

import main
import web_panel as wp
from core.nvenc_worker import _list_media_chunks, _numbered_video_chunks


def test_count_recording_segments_ignores_init_and_other_files(tmp_path):
    session = tmp_path / "Modelo-Chaturbate-2026-12-27T19_00_00+01_00"
    (session / "video").mkdir(parents=True)
    (session / "audio").mkdir()
    (session / "video" / "000000_init.mp4").write_bytes(b"init")
    (session / "video" / "000001.m4s").write_bytes(b"v")
    (session / "video" / "000002.m4s").write_bytes(b"v")
    (session / "audio" / "000000_init.mp4").write_bytes(b"init")
    (session / "audio" / "000001.m4s").write_bytes(b"a")
    (session / "notes.txt").write_text("x", encoding="utf-8")

    assert main._count_recording_segments(session) == 3
    assert main._count_recording_segments(tmp_path / "no-existe") == 0


def test_list_and_number_video_chunks(tmp_path):
    vdir = tmp_path / "video"
    vdir.mkdir()
    for name in ("000000_init.mp4", "000002.mp4", "000001.mp4", "notes.txt", "000010.mp4"):
        (vdir / name).write_bytes(b"x")

    chunks = _list_media_chunks(vdir)
    assert [p.name for p in chunks] == [
        "000000_init.mp4", "000001.mp4", "000002.mp4", "000010.mp4",
    ]
    assert [(n, p.name) for n, p in _numbered_video_chunks(vdir)] == [
        (1, "000001.mp4"), (2, "000002.mp4"), (10, "000010.mp4"),
    ]
    assert _list_media_chunks(tmp_path / "missing") == []
    assert _numbered_video_chunks(tmp_path / "missing") == []


def test_order_thumb_candidates_missing_and_oldest_first():
    rows = [{"name": "B"}, {"name": "A"}, {"name": "C"}, {"name": "D"}]
    mtimes = {"B": 100.0, "A": 50.0, "D": 200.0}  # C no tiene miniatura (0)
    ordered = wp.order_thumb_candidates(rows, mtimes)
    assert [r["name"] for r in ordered] == ["C", "A", "B", "D"]
