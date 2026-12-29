import asyncio
import json

from core.app_state import AppState
from core.config_manager import ConfigManager, DEFAULT_CONFIG
from core.session_manager import SessionManager
from main import record_worker
from web_panel import apply_settings_mapping


def test_add_focus_persists_and_is_idempotent(data_dir):
    state = AppState(data_dir / "app_state.json")
    assert state.add_focus("chaturbate::nueva") is True
    assert state.add_focus("chaturbate::nueva") is False
    assert "chaturbate::nueva" in state.focus_models
    saved = json.loads((data_dir / "app_state.json").read_text(encoding="utf-8"))
    assert saved["focus_models"] == ["chaturbate::nueva"]


def test_stop_session_cancels_recording_and_marks_paused(data_dir):
    async def scenario():
        mgr = SessionManager(asyncio.Queue())
        started = asyncio.Event()

        async def fake_record():
            started.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                assert "chaturbate::modelo" in mgr.paused_keys
                mgr.paused_keys.discard("chaturbate::modelo")
                raise

        await mgr.register_session("Modelo", "Chaturbate", fake_record())
        await started.wait()
        assert await mgr.stop_session("Modelo", "Chaturbate") is True
        task = mgr.active_sessions["chaturbate::modelo"]
        await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled()
        assert await mgr.stop_session("Modelo", "Chaturbate") is False

    asyncio.run(scenario())


def test_pausing_keeps_partial_recording_and_queues_render(data_dir):
    async def scenario():
        render_queue = asyncio.Queue()
        mgr = SessionManager(render_queue)
        cm = ConfigManager(data_dir / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(data_dir / "temp")
        started = asyncio.Event()

        class FakeConnector:
            headers = {}
            media_urls = {}
            media_variants = {}

            async def record_stream(self, stream_url, session_dir, stop_event=None):
                (session_dir / "video").mkdir(parents=True, exist_ok=True)
                (session_dir / "video" / "seg001.ts").write_bytes(b"x" * 16)
                started.set()
                await asyncio.sleep(60)

        await mgr.register_session(
            "Modelo",
            "Chaturbate",
            record_worker(
                FakeConnector(), {"username": "Modelo", "platform": "Chaturbate"},
                "http://live", cm, mgr, mgr.record_stop_event,
            ),
        )
        await started.wait()
        assert await mgr.stop_session("Modelo", "Chaturbate") is True
        task = mgr.active_sessions["chaturbate::modelo"]
        await asyncio.gather(task, return_exceptions=True)
        assert mgr.session_dirs == {}
        assert render_queue.qsize() == 1
        session_dir, name = render_queue.get_nowait()
        assert name.startswith("Modelo-Chaturbate-")
        assert (session_dir / "video" / "seg001.ts").exists()

    asyncio.run(scenario())


def test_focus_new_models_setting(data_dir):
    assert DEFAULT_CONFIG["settings"]["focus_new_models"] is False
    cm = ConfigManager(data_dir / "config.yaml")
    apply_settings_mapping(cm, {"focus_new_models": True}, manage_autostart=False)
    assert cm.data["settings"]["focus_new_models"] is True
    apply_settings_mapping(cm, {}, manage_autostart=False)
    assert cm.data["settings"]["focus_new_models"] is False


def test_record_worker_reintenta_pronto_si_el_enlace_caduco(data_dir):
    import time
    from pathlib import Path

    async def scenario():
        render_queue = asyncio.Queue()
        mgr = SessionManager(render_queue)
        cm = ConfigManager(data_dir / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(data_dir / "temp")

        class FakeConnector:
            headers = {}
            media_urls = {}
            media_variants = {}
            record_outcomes = {}

            async def record_stream(self, stream_url, session_dir, stop_event=None):
                self.record_outcomes[Path(session_dir).name] = "link_expired"
                return session_dir

        connector = FakeConnector()
        t0 = time.time()
        await record_worker(
            connector, {"username": "Modelo", "platform": "Chaturbate"},
            "http://live", cm, mgr, mgr.record_stop_event,
        )
        assert render_queue.empty()
        backoff = mgr.check_backoff["chaturbate::modelo"]
        assert t0 + 3.0 <= backoff <= time.time() + 8.0
        assert connector.record_outcomes == {}
        assert not any((Path(cm.data["paths"]["temp_dir"])).glob("Modelo-Chaturbate-*"))

    asyncio.run(scenario())


def test_record_worker_link_expired_repite_backoff_creciente(data_dir):
    import time
    from pathlib import Path

    async def scenario():
        mgr = SessionManager(asyncio.Queue())
        cm = ConfigManager(data_dir / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(data_dir / "temp")

        class FakeConnector:
            headers = {}
            media_urls = {}
            media_variants = {}
            media_secrets = {}
            record_outcomes = {}

            async def record_stream(self, stream_url, session_dir, stop_event=None):
                self.record_outcomes[Path(session_dir).name] = "link_expired"
                return session_dir

        connector = FakeConnector()
        key = "stripchat::modelo"
        expected = [5.0, 30.0, 60.0]
        for want in expected:
            t0 = time.time()
            await record_worker(
                connector, {"username": "Modelo", "platform": "Stripchat"},
                "http://live", cm, mgr, mgr.record_stop_event,
            )
            delay = mgr.check_backoff[key] - t0
            assert want - 2.0 <= delay <= want + 5.0
        assert mgr.master_failures[key] == 3

    asyncio.run(scenario())


def test_record_worker_master_404_aplica_backoff_creciente(data_dir):
    import time
    from pathlib import Path

    async def scenario():
        render_queue = asyncio.Queue()
        mgr = SessionManager(render_queue)
        cm = ConfigManager(data_dir / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(data_dir / "temp")

        class FakeConnector:
            headers = {}
            media_urls = {}
            media_variants = {}
            media_secrets = {}
            record_outcomes = {}

            async def record_stream(self, stream_url, session_dir, stop_event=None):
                self.record_outcomes[Path(session_dir).name] = "master_not_found"
                return session_dir

        connector = FakeConnector()
        key = "stripchat::modelo"
        delays = []
        for expected in (30.0, 60.0):
            t0 = time.time()
            await record_worker(
                connector, {"username": "Modelo", "platform": "Stripchat"},
                "http://live", cm, mgr, mgr.record_stop_event,
            )
            backoff = mgr.check_backoff[key]
            delays.append(backoff - t0)
            assert expected - 5.0 <= delays[-1] <= expected + 8.0
            assert mgr.wake_event.is_set()
            assert connector.record_outcomes == {}
            assert not any(Path(cm.data["paths"]["temp_dir"]).glob("Modelo-Stripchat-*"))
        assert delays[1] > delays[0] + 20.0
        assert mgr.master_failures[key] == 2

    asyncio.run(scenario())


def test_record_worker_descarta_captura_si_aparece_calidad_superior(data_dir):
    import time
    from pathlib import Path

    async def scenario():
        render_queue = asyncio.Queue()
        mgr = SessionManager(render_queue)
        cm = ConfigManager(data_dir / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(data_dir / "temp")

        class FakeConnector:
            headers = {}
            media_urls = {}
            media_variants = {}
            media_secrets = {}
            record_outcomes = {}

            async def record_stream(self, stream_url, session_dir, stop_event=None):
                video = Path(session_dir) / "video"
                video.mkdir(parents=True, exist_ok=True)
                (video / "000001.mp4").write_bytes(b"low")
                self.record_outcomes[Path(session_dir).name] = "variant_upgraded"
                return session_dir

        connector = FakeConnector()
        t0 = time.time()
        await record_worker(
            connector, {"username": "Modelo", "platform": "Stripchat"},
            "http://live", cm, mgr, mgr.record_stop_event,
        )
        assert render_queue.empty()
        backoff = mgr.check_backoff["stripchat::modelo"]
        assert t0 + 0.5 <= backoff <= time.time() + 3.0
        assert connector.record_outcomes == {}
        assert mgr.wake_event.is_set()
        assert not any(Path(cm.data["paths"]["temp_dir"]).glob("Modelo-Stripchat-*"))

    asyncio.run(scenario())


def test_record_worker_no_renderiza_sesion_solo_audio(data_dir):
    import asyncio
    from pathlib import Path

    async def scenario():
        render_queue = asyncio.Queue()
        mgr = SessionManager(render_queue)
        cm = ConfigManager(data_dir / "config.yaml")
        cm.data["paths"]["temp_dir"] = str(data_dir / "temp")

        class FakeConnector:
            headers = {}
            media_urls = {}
            media_variants = {}
            record_outcomes = {}

            async def record_stream(self, stream_url, session_dir, stop_event=None):
                (session_dir / "audio").mkdir(parents=True, exist_ok=True)
                (session_dir / "audio" / "000001.mp4").write_bytes(b"audio")
                return session_dir

        await record_worker(
            FakeConnector(), {"username": "Modelo", "platform": "Chaturbate"},
            "http://live", cm, mgr, mgr.record_stop_event,
        )
        assert render_queue.empty()
        assert "chaturbate::modelo" in mgr.check_backoff
        assert not any(Path(cm.data["paths"]["temp_dir"]).glob("Modelo-Chaturbate-*"))

    asyncio.run(scenario())
