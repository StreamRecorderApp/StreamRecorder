"""Pausa temporal de la vigilancia y exportación de diagnóstico redactado."""
import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace

from aiohttp.test_utils import TestClient, TestServer

import api
import main
import web_panel as wp
from core import auth, log_buffer
from core.config_manager import ConfigManager
from core.session_manager import SessionManager


def test_pausa_temporal_de_la_vigilancia():
    mgr = SessionManager(asyncio.Queue())
    mgr.recording_enabled = True
    assert mgr.is_watch_paused() is False
    until = mgr.pause_watching(60)
    assert until > time.time() + 50
    assert mgr.is_watch_paused() is True
    assert mgr.watch_pause_remaining() > 50
    mgr.resume_watching()
    assert mgr.is_watch_paused() is False
    # El tiempo cumplido se limpia solo
    mgr.watch_paused_until = time.time() - 1
    assert mgr.is_watch_paused() is False
    assert mgr.watch_paused_until is None


def test_check_target_no_consulta_plataformas_en_pausa(tmp_path):
    calls = []

    class Conn:
        unrecordable = {}

        async def get_stream_url(self, username):
            calls.append(username)
            return None

    mgr = SessionManager(asyncio.Queue())
    mgr.recording_enabled = True
    mgr.state = SimpleNamespace(in_focus=lambda key: True, focus_models=set())
    mgr.pause_watching(60)
    cm = SimpleNamespace(data={
        "settings": {"check_interval_seconds": 30},
        "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
    })
    asyncio.run(main._check_target(
        {"platform": "Chaturbate", "username": "Modelo"}, Conn(), cm, mgr,
        asyncio.Event(), 30,
    ))
    assert calls == []


def _client(config_mgr, session_mgr):
    app = wp.create_web_app(config_mgr, session_mgr, asyncio.Queue())
    return TestClient(TestServer(app))


def test_api_pausa_y_reanuda(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    cfg = ConfigManager(tmp_path / "config.yaml")
    mgr = SessionManager(asyncio.Queue())
    mgr.start_recording()
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}

    async def run():
        async with _client(cfg, mgr) as client:
            async with client.post("/api/recording", json={"action": "pause", "minutes": 5}, headers=headers) as resp:
                data = await resp.json()
            assert data["ok"] and data["paused_until"] > time.time()
            assert mgr.is_watch_paused()
            async with client.post("/api/recording", json={"action": "resume"}, headers=headers) as resp:
                data = await resp.json()
            assert data["ok"] and data["paused_until"] is None
            assert not mgr.is_watch_paused()

    asyncio.run(run())


def test_diagnostico_redacta_secretos_y_guarda_archivo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    cfg = ConfigManager(tmp_path / "config.yaml")
    cfg.data["settings"].update({
        "telegram_bot_token": "123456:SUPERSECRETO",
        "telegram_chat_id": "999",
        "webhook_url": "https://discord.com/api/webhooks/123/secret",
        "proxy_url": "http://user:pass@proxy.example:8080",
        "video_codec": "h264",
    })
    cfg.save()
    mgr = SessionManager(asyncio.Queue())
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}
    log_buffer.reset_for_tests()
    log_buffer._lines.append(("12:00:00", "info", "GET https://x.test/a?token=abc&x=1"))
    log_buffer._lines.append(("12:00:01", "error", "https://api.telegram.org/bot123:SECRETO/getMe"))

    async def run():
        async with _client(cfg, mgr) as client:
            async with client.get("/api/diagnostics", headers=headers) as resp:
                data = await resp.json()
            assert resp.status == 200
        async with _client(cfg, mgr) as client:
            async with client.post("/api/diagnostics", json={"app_version": "1.2.3"}, headers=headers) as resp:
                res = await resp.json()
            assert res["ok"] and Path(res["path"]).is_file()
        return data, Path(res["path"])

    data, saved = asyncio.run(run())
    settings = data["settings"]
    assert settings["telegram_bot_token"] == "[redacted]"
    assert settings["telegram_chat_id"] == "[redacted]"
    assert settings["webhook_url"] == "[redacted]"
    assert "user:pass" not in settings["proxy_url"]
    assert settings["video_codec"] == "h264"
    logs = "\n".join(data["logs"]["lines"])
    assert "token=abc" not in logs and "SECRETO" not in logs
    assert data["app"]["version"] is None
    doc = json.loads(saved.read_text(encoding="utf-8"))
    assert doc["app"]["version"] == "1.2.3"
    assert doc["settings"]["telegram_bot_token"] == "[redacted]"


def test_redaccion_de_texto_y_rutas():
    assert api._redact_diag_text("x?token=abc&sig=def") == "x?token=[redacted]&sig=[redacted]"
    assert "SECRETO" not in api._redact_diag_text("https://api.telegram.org/bot123:SECRETO/getMe")
    home = str(Path.home())
    assert api._redact_diag_path(home + "/videos") == "~/videos"


def test_pausa_temporal_en_vuelo_no_arranca_grabacion(tmp_path, monkeypatch):
    class Store:
        def get_settings(self, key):
            return {}

        def get_priority(self, key):
            return 1

        def wants_notify(self, key):
            return False

        def is_enabled(self, key):
            return True

    monkeypatch.setattr(main.models_store, "get_store", lambda: Store())
    entered = asyncio.Event()
    release = asyncio.Event()
    recorded = []

    class Conn:
        unrecordable = {}

        async def get_stream_url(self, username):
            entered.set()
            await release.wait()
            return "https://cdn.example/live.m3u8"

        async def record_stream(self, stream_url, session_dir, stop_event=None):
            recorded.append(stream_url)

    async def run():
        mgr = SessionManager(asyncio.Queue())
        mgr.recording_enabled = True
        mgr.state = SimpleNamespace(in_focus=lambda key: True, focus_models=set())
        cm = ConfigManager(tmp_path / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(tmp_path / "temp")
        cm.data["paths"]["output_dir"] = str(tmp_path / "out")
        cm.data["settings"]["notify_on_live"] = False
        task = asyncio.create_task(main._check_target(
            {"platform": "Chaturbate", "username": "Modelo"}, Conn(), cm, mgr,
            asyncio.Event(), 30,
        ))
        await entered.wait()
        mgr.pause_watching(60)
        release.set()
        await asyncio.wait_for(task, 2.0)
        await asyncio.sleep(0.05)
        for pending in list(mgr.active_sessions.values()):
            pending.cancel()
        await asyncio.gather(*mgr.active_sessions.values(), return_exceptions=True)
        assert recorded == []
        assert "chaturbate::modelo" not in mgr.check_backoff

    asyncio.run(run())


def test_pausa_de_modelo_en_vuelo_no_arranca_grabacion(tmp_path, monkeypatch):
    class Store:
        def __init__(self):
            self.enabled = True

        def get_settings(self, key):
            return {}

        def get_priority(self, key):
            return 1

        def wants_notify(self, key):
            return False

        def is_enabled(self, key):
            return self.enabled

    store = Store()
    monkeypatch.setattr(main.models_store, "get_store", lambda: store)
    entered = asyncio.Event()
    release = asyncio.Event()
    recorded = []

    class Conn:
        unrecordable = {}

        async def get_stream_url(self, username):
            entered.set()
            await release.wait()
            return "https://cdn.example/live.m3u8"

        async def record_stream(self, stream_url, session_dir, stop_event=None):
            recorded.append(stream_url)

    async def run():
        mgr = SessionManager(asyncio.Queue())
        mgr.recording_enabled = True
        mgr.state = SimpleNamespace(in_focus=lambda key: True, focus_models=set())
        cm = ConfigManager(tmp_path / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(tmp_path / "temp")
        cm.data["paths"]["output_dir"] = str(tmp_path / "out")
        cm.data["settings"]["notify_on_live"] = False
        task = asyncio.create_task(main._check_target(
            {"platform": "Chaturbate", "username": "Modelo"}, Conn(), cm, mgr,
            asyncio.Event(), 30,
        ))
        await entered.wait()
        store.enabled = False  # el usuario pausa la modelo mientras se comprueba
        release.set()
        await asyncio.wait_for(task, 2.0)
        await asyncio.sleep(0.05)
        for pending in list(mgr.active_sessions.values()):
            pending.cancel()
        await asyncio.gather(*mgr.active_sessions.values(), return_exceptions=True)
        assert recorded == []

    asyncio.run(run())
