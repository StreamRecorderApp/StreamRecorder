from core.postprocess import SESSION_RE, PostProcessor, clean_model_key, format_session_time, parse_session_name
import asyncio
from datetime import datetime, timedelta, timezone
import json
import time
from types import SimpleNamespace


def test_parse_session_name():
    parsed = parse_session_name("Example_Model-Chaturbate-2026-12-07T21_14_08+01_00.mp4")
    assert parsed is not None
    key, start = parsed
    assert key == "chaturbate::example_model"
    assert start > 0


def test_parse_session_name_with_hyphen_in_user():
    parsed = parse_session_name("my-model-Stripchat-2026-12-07T21_14_08+01_00")
    assert parsed is not None
    assert parsed[0] == "stripchat::my-model"


def test_parse_session_name_rejects_other_files():
    assert parse_session_name("hola.mp4") is None
    assert parse_session_name("Modelo-Chaturbate-sin-fecha.mp4") is None
    assert not SESSION_RE.match("Modelo-Chaturbate-sin-fecha")


def test_clean_model_key():
    assert clean_model_key("Chaturbate::_user") == "Chaturbate::user"
    assert clean_model_key("chaturbate::user") == "chaturbate::user"


def _post(tmp_path, max_renders=1):
    cfg = SimpleNamespace(data={
        "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path),
                  "ffmpeg_path": "ffmpeg"},
        "settings": {"merge_gap_minutes": 10, "min_recording_seconds": 0,
                     "max_concurrent_renders": max_renders},
    })
    return PostProcessor(cfg)


def test_parse_session_name_uses_the_embedded_timezone_offset():
    """El sufijo +01_00 manda aunque el sistema esté en otra zona horaria (issue #19)."""
    parsed = parse_session_name("Modelo-Chaturbate-2026-12-27T00_29_19+01_00.mp4")
    assert parsed is not None
    expected = datetime(2026, 12, 27, 0, 29, 19, tzinfo=timezone(timedelta(hours=1))).timestamp()
    assert parsed[1] == expected
    negative = parse_session_name("Modelo-Stripchat-2026-12-26T19_29_19-05_00")
    assert negative is not None
    assert negative[1] == datetime(2026, 12, 26, 19, 29, 19,
                                   tzinfo=timezone(timedelta(hours=-5))).timestamp()
    assert format_session_time(expected, "Modelo-Chaturbate-2026-12-27T00_29_19+01_00") == \
        "2026-12-27T00_29_19"


def test_finalize_closes_immediately_when_watching_is_stopped(tmp_path):
    post = _post(tmp_path)
    video = tmp_path / "UserA-Stripchat-2026-12-27T00_00_00+01_00.mp4"
    video.write_bytes(b"x")
    now = time.time()
    (tmp_path / ".render_candidates.json").write_text(json.dumps([{
        "path": str(video), "model": "stripchat::usera", "start": now - 5, "duration": 2.0,
        "w": 1280, "h": 720, "codec": "h264", "session": video.stem,
    }]), encoding="utf-8")
    calls = []

    def fake_close(chain, min_secs, job=None):
        calls.append(chain)
        return "ok"

    post._close_chain = fake_close
    assert post.finalize(set(), watching=True) == []
    assert calls == []
    assert post.finalize(set(), watching=False) == ["ok"]
    assert len(calls) == 1


def test_merged_chain_calls_on_merged_callback(tmp_path):
    post = _post(tmp_path)
    first = tmp_path / "Modelo-Stripchat-2026-12-27T00_00_00+01_00.mp4"
    second = tmp_path / "Modelo-Stripchat-2026-12-27T00_05_00+01_00.mp4"
    first.write_bytes(b"x")
    second.write_bytes(b"y")
    chain = [{
        "path": str(first), "model": "stripchat::modelo", "start": 1000.0, "duration": 300.0,
        "w": 1280, "h": 720, "codec": "h264", "session": first.stem,
        "username": "Modelo", "platform": "Stripchat",
    }, {
        "path": str(second), "model": "stripchat::modelo", "start": 1300.0, "duration": 120.0,
        "w": 1280, "h": 720, "codec": "h264", "session": second.stem,
        "username": "Modelo", "platform": "Stripchat",
    }]
    post._concat = lambda files, target, job=None: 420.0
    merged = []
    post.on_merged = lambda target, pieces, total: merged.append((target, pieces, total))

    post._close_chain(chain, 0)

    assert len(merged) == 1
    assert merged[0][0] == first
    assert merged[0][1] == [first, second]
    assert merged[0][2] == 420.0


def test_finalize_tracks_active_and_queued_merges(tmp_path):
    post = _post(tmp_path)
    pieces = []
    for idx, (name, start) in enumerate([
        ("UserA-Stripchat-2026-12-22T10_00_00+01_00", 1000),
        ("UserA-Stripchat-2026-12-22T10_00_10+01_00", 1010),
        ("UserB-Stripchat-2026-12-22T10_00_00+01_00", 2000),
        ("UserB-Stripchat-2026-12-22T10_00_10+01_00", 2010),
    ]):
        f = tmp_path / f"{name}.mp4"
        f.write_bytes(b"x")
        pieces.append({
            "path": str(f), "model": name.split("-")[0].lower() + "::user" + name.split("-")[0][-1].lower(),
            "start": start, "duration": 10.0, "w": 1280, "h": 720, "codec": "h264",
            "session": name,
        })
    (tmp_path / ".render_candidates.json").write_text(
        json.dumps(pieces), encoding="utf-8")

    snapshots = []

    def fake_close(chain, min_secs, job=None):
        jobs = post.active_jobs()
        snapshots.append({j["name"]: j["stage"] for j in jobs})
        return f"merged {len(chain)}"

    post._close_chain = fake_close
    messages = post.finalize(set())

    assert len(messages) == 2
    assert len(snapshots) == 2
    # mientras se une la primera cadena, la segunda ya aparece en cola
    assert len(snapshots[0]) == 2
    assert sorted(snapshots[0].values()) == ["merging", "queued"]
    assert sorted(snapshots[1].values()) == ["merging"]
    assert post.active_jobs() == []
    assert not json.loads((tmp_path / ".render_candidates.json").read_text(encoding="utf-8"))


def test_finalize_une_varias_cadenas_a_la_vez_segun_ajuste(tmp_path):
    import threading

    post = _post(tmp_path, max_renders=4)
    pieces = []
    for idx in range(4):
        for minute in (0, 1):
            name = f"User{idx}-Stripchat-2026-12-22T10_0{minute}_00+01_00"
            (tmp_path / f"{name}.mp4").write_bytes(b"x")
            pieces.append({
                "path": str(tmp_path / f"{name}.mp4"), "model": f"stripchat::user{idx}",
                "start": 1000 + idx * 100 + minute * 10, "duration": 10.0,
                "w": 1280, "h": 720, "codec": "h264", "session": name,
            })
    (tmp_path / ".render_candidates.json").write_text(
        json.dumps(pieces), encoding="utf-8")

    barrier = threading.Barrier(4, timeout=3)
    concurrent = []
    lock = threading.Lock()

    def fake_close(chain, min_secs, job=None):
        jobs = post.active_jobs()
        with lock:
            concurrent.append(sum(1 for j in jobs if j["stage"] == "merging"))
        barrier.wait()
        return f"merged {len(chain)}"

    post._close_chain = fake_close
    messages = post.finalize(set(), force=True)

    assert len(messages) == 4
    assert max(concurrent) >= 4
    assert post.active_jobs() == []


def test_extract_nvenc_progress_includes_background_merges(tmp_path):
    from web_panel import _extract_nvenc_progress
    sm = SimpleNamespace(render_progress={})
    queue = asyncio.Queue()
    job = {
        "name": "UserA-Stripchat-2026-12-22T10_00_00+01_00", "pieces": 3,
        "total_seconds": 180.0, "queued_at": 1.0, "started_at": 1.0,
        "stage": "merging", "elapsed": 42.0, "waiting": 42.0,
    }
    post = SimpleNamespace(active_jobs=lambda: [job])
    total, items = asyncio.run(_extract_nvenc_progress(sm, queue, tmp_path, "ffprobe", post=post))
    assert total == 1
    assert items[0]["is_working"] is True
    assert "3 trozos" in items[0]["label"]
    assert items[0]["elapsed_str"].startswith("Uniendo:")


def test_extract_nvenc_progress_shows_queued_merge(tmp_path):
    from web_panel import _extract_nvenc_progress
    sm = SimpleNamespace(render_progress={})
    queue = asyncio.Queue()
    job = {
        "name": "UserA-Stripchat-2026-12-22T10_00_00+01_00", "pieces": 2,
        "total_seconds": 90.0, "queued_at": 1.0, "started_at": None,
        "stage": "queued", "elapsed": 0.0, "waiting": 30.0,
    }
    post = SimpleNamespace(active_jobs=lambda: [job])
    total, items = asyncio.run(_extract_nvenc_progress(sm, queue, tmp_path, "ffprobe", post=post))
    assert total == 1
    assert items[0]["is_working"] is False
    assert "En cola" in items[0]["label"]

def test_short_final_video_is_moved_aside_not_deleted(tmp_path):
    """El ajuste de duración mínima no puede borrar sin rastro un vídeo final."""
    cfg = SimpleNamespace(data={
        "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path), "ffmpeg_path": "ffmpeg"},
        "settings": {"merge_gap_minutes": 10, "min_recording_seconds": 60},
    })
    post = PostProcessor(cfg)
    alerts = []
    post.notifier = lambda title, msg: alerts.append((title, msg))
    video = tmp_path / "UserA-Stripchat-2026-12-22T10_00_00+01_00.mp4"
    video.write_bytes(b"x")
    (tmp_path / ".render_candidates.json").write_text(json.dumps([{
        "path": str(video), "model": "stripchat::usera", "start": 1000, "duration": 10.0,
        "w": 1280, "h": 720, "codec": "h264", "session": video.stem,
    }]), encoding="utf-8")

    post.finalize(set(), force=True)

    assert not video.exists()
    saved = list((tmp_path / "Descartados").glob("*.mp4"))
    assert len(saved) == 1 and saved[0].read_bytes() == b"x"
    assert alerts and "Descartados" in alerts[0][1]


def test_short_final_video_moves_across_drives_without_deleting(tmp_path, monkeypatch):
    """WinError 17 (otra unidad) no puede impedir apartar el descartado ni borrarlo."""
    import os

    cfg = SimpleNamespace(data={
        "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path), "ffmpeg_path": "ffmpeg"},
        "settings": {"merge_gap_minutes": 10, "min_recording_seconds": 60},
    })
    post = PostProcessor(cfg)
    alerts = []
    post.notifier = lambda title, msg: alerts.append((title, msg))
    video = tmp_path / "UserA-AmateurTV-2026-12-22T10_00_00+01_00.mp4"
    video.write_bytes(b"cross-drive")
    (tmp_path / ".render_candidates.json").write_text(json.dumps([{
        "path": str(video), "model": "amateurtv::usera", "start": 1000, "duration": 10.0,
        "w": 1280, "h": 720, "codec": "h264", "session": video.stem,
    }]), encoding="utf-8")

    def refuse_rename(src, dst):
        raise OSError(17, "El sistema no puede mover el archivo a otra unidad de disco")

    monkeypatch.setattr(os, "rename", refuse_rename)
    post.finalize(set(), force=True)

    saved = list((tmp_path / "Descartados").glob("*.mp4"))
    assert len(saved) == 1 and saved[0].read_bytes() == b"cross-drive"
    assert not video.exists()
    assert alerts and "Descartados" in alerts[0][1]


def test_short_final_video_is_kept_if_it_cannot_be_moved_aside(tmp_path, monkeypatch):
    """Si apartar el vídeo falla del todo, se conserva en su sitio (no se borra)."""
    import core.postprocess as postprocess

    cfg = SimpleNamespace(data={
        "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path), "ffmpeg_path": "ffmpeg"},
        "settings": {"merge_gap_minutes": 10, "min_recording_seconds": 60},
    })
    post = PostProcessor(cfg)
    video = tmp_path / "UserA-AmateurTV-2026-12-22T10_00_00+01_00.mp4"
    video.write_bytes(b"keep-me")
    (tmp_path / ".render_candidates.json").write_text(json.dumps([{
        "path": str(video), "model": "amateurtv::usera", "start": 1000, "duration": 10.0,
        "w": 1280, "h": 720, "codec": "h264", "session": video.stem,
    }]), encoding="utf-8")

    def boom(src, dst):
        raise OSError(17, "disco lleno")

    monkeypatch.setattr(postprocess.shutil, "move", boom)
    post.finalize(set(), force=True)

    assert video.exists() and video.read_bytes() == b"keep-me"
