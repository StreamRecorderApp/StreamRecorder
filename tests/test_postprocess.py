from core.postprocess import SESSION_RE, PostProcessor, clean_model_key, parse_session_name
import asyncio
import json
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


def _post(tmp_path):
    cfg = SimpleNamespace(data={
        "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path),
                  "ffmpeg_path": "ffmpeg"},
        "settings": {"merge_gap_minutes": 10, "min_recording_seconds": 0},
    })
    return PostProcessor(cfg)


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
