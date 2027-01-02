"""Viewers de Stripchat y ajuste de intervalo de refresco de espectadores."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import platforms.base as base_module
import platforms.stripchat as stripchat_module
from platforms.stripchat import StripchatPlatform


class _Resp:
    status = 200

    def __init__(self, text: str) -> None:
        self._text = text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def text(self, errors="ignore") -> str:
        return self._text


class _Session:
    def __init__(self, text: str) -> None:
        self.text = text

    def get(self, *args, **kwargs):
        return _Resp(self.text)


def _stripchat(monkeypatch, text: str, settings: dict | None = None) -> StripchatPlatform:
    async def fake_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(stripchat_module._HostThrottle, "wait", classmethod(fake_wait))
    return StripchatPlatform(_Session(text), settings or {})


def test_stripchat_guarda_viewers_del_bloque_de_la_modelo(monkeypatch):
    html = (
        '{"cards":[{"username":"otra","numUsers":9999,"streamName":"11111111"}],'
        '"viewCamBase":{"model":{"id":180412567,"username":"Lust_One_",'
        '"status":"public","isLive":true,"streamName":"180412567",'
        '"hlsStreamHost":"doppiocdn.media","numUsers":702}}}'
    )
    plat = _stripchat(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Lust_One_"))
    assert url == "https://edge-hls.doppiocdn.media/hls/180412567/master/180412567_auto.m3u8"
    assert plat.viewer_counts["lust_one_"] == 702


def test_stripchat_limpia_viewers_si_no_esta_publico(monkeypatch):
    html = (
        '{"viewCamBase":{"model":{"status":"private","isLive":true,'
        '"streamName":"180412567","numUsers":99}}}'
    )
    plat = _stripchat(monkeypatch, html)
    plat.viewer_counts["lust_one_"] = 702
    assert asyncio.run(plat.get_stream_url("Lust_One_")) is None
    assert "lust_one_" not in plat.viewer_counts


def test_stripchat_sin_numusers_no_conserva_valor_viejo(monkeypatch):
    html = (
        '{"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"180412567","hlsStreamHost":"doppiocdn.media"}}}'
    )
    plat = _stripchat(monkeypatch, html)
    plat.viewer_counts["lust_one_"] = 702
    assert asyncio.run(plat.get_stream_url("Lust_One_")) is not None
    assert "lust_one_" not in plat.viewer_counts


def test_viewers_refresh_respeta_el_intervalo_configurado(monkeypatch):
    p = StripchatPlatform(object(), {"viewers_refresh_seconds": 60})
    now = {"t": 1000.0}
    monkeypatch.setattr(base_module.time, "monotonic", lambda: now["t"])

    p._remember_viewers("Ana", {"num_viewers": 100})
    assert p.viewer_counts["ana"] == 100

    now["t"] += 30
    p._remember_viewers("Ana", {"num_viewers": 200})
    assert p.viewer_counts["ana"] == 100

    now["t"] += 31
    p._remember_viewers("Ana", {"num_viewers": 300})
    assert p.viewer_counts["ana"] == 300


def test_viewers_refresh_cero_actualiza_en_cada_ciclo(monkeypatch):
    p = StripchatPlatform(object(), {"viewers_refresh_seconds": 0})
    monkeypatch.setattr(base_module.time, "monotonic", lambda: 1000.0)
    p._remember_viewers("Ana", {"num_viewers": 100})
    p._remember_viewers("Ana", {"num_viewers": 200})
    assert p.viewer_counts["ana"] == 200


def test_viewers_refresh_permite_limpiar_y_bajar_a_cero(monkeypatch):
    p = StripchatPlatform(object(), {"viewers_refresh_seconds": 60})
    now = {"t": 1000.0}
    monkeypatch.setattr(base_module.time, "monotonic", lambda: now["t"])
    p._remember_viewers("Ana", {"num_viewers": 100})

    now["t"] += 1
    p._remember_viewers("Ana", {"status": "offline"})
    assert "ana" not in p.viewer_counts

    now["t"] += 1
    p._remember_viewers("Ana", {"num_viewers": 50})
    assert p.viewer_counts["ana"] == 50

    now["t"] += 1
    p._remember_viewers("Ana", {"num_viewers": 0})
    assert p.viewer_counts["ana"] == 0


def test_config_manager_incluye_viewers_refresh_por_defecto(tmp_path):
    from core.config_manager import ConfigManager
    cm = ConfigManager(tmp_path / "config.yaml")
    assert cm.data["settings"]["viewers_refresh_seconds"] == 30


def test_apply_settings_mapping_valida_viewers_refresh(tmp_path):
    import web_panel as wp
    from core.config_manager import ConfigManager
    cm = ConfigManager(tmp_path / "config.yaml")

    wp.apply_settings_mapping(cm, {"viewers_refresh_seconds": "45"}, manage_autostart=False)
    assert cm.data["settings"]["viewers_refresh_seconds"] == 45

    wp.apply_settings_mapping(cm, {"viewers_refresh_seconds": 0}, manage_autostart=False)
    assert cm.data["settings"]["viewers_refresh_seconds"] == 0

    wp.apply_settings_mapping(cm, {"viewers_refresh_seconds": -5}, manage_autostart=False)
    assert cm.data["settings"]["viewers_refresh_seconds"] == 0


def test_ajustes_y_docs_exponen_viewers_refresh():
    root = Path(__file__).resolve().parent.parent
    settings_view = (root / "app/src/lib/views/SettingsView.svelte").read_text(encoding="utf-8")
    en = (root / "app/src/lib/locales/en.ts").read_text(encoding="utf-8")
    es = (root / "app/src/lib/locales/es.ts").read_text(encoding="utf-8")
    docs_en = (root / "website/docs/settings.md").read_text(encoding="utf-8")
    docs_es = (root / "website/i18n/es/docusaurus-plugin-content-docs/current/settings.md").read_text(
        encoding="utf-8")
    assert "viewers_refresh_seconds" in settings_view
    assert "set.viewersRefresh" in en and "set.viewersRefreshHint" in en
    assert "set.viewersRefresh" in es and "set.viewersRefreshHint" in es
    assert "viewers_refresh_seconds" in docs_en
    assert "viewers_refresh_seconds" in docs_es


def test_poll_loop_refresca_viewers_de_grabacion_activa(tmp_path, monkeypatch):
    import main
    from core.session_manager import SessionManager

    async def run():
        models = [{"platform": "Chaturbate", "username": "cb1"}]
        monkeypatch.setattr(main, "load_targets", lambda: models)

        class Store:
            def get_priority(self, key):
                return 1

            def get_settings(self, key):
                return {}

            def wants_notify(self, key):
                return False

            def is_enabled(self, key):
                return True

        monkeypatch.setattr(main.models_store, "get_store", lambda: Store())
        calls = []

        class Conn:
            def __init__(self):
                self.settings = {}
                self.viewer_counts = {}
                self.unrecordable = {}

            async def get_stream_url(self, user):
                calls.append(user)
                self.viewer_counts[user.lower()] = 100 + len(calls)
                return "https://edge.example/live.m3u8"

        conn = Conn()
        config = SimpleNamespace(
            data={
                "settings": {
                    "check_interval_seconds": 30,
                    "viewers_refresh_seconds": 0.05,
                    "min_free_gb": 0,
                    "max_concurrent_recordings": 0,
                },
                "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
            },
            reload_if_changed=lambda max_age=2.0: None,
            reload=lambda: None,
        )
        mgr = SessionManager(asyncio.Queue())
        mgr.recording_enabled = True
        mgr.state = SimpleNamespace(focus_models=set(), in_focus=lambda key: True)
        hold = asyncio.create_task(asyncio.sleep(5))
        mgr.active_sessions["chaturbate::cb1"] = hold
        stop = asyncio.Event()
        task = asyncio.create_task(main.poll_loop(config, mgr, {"chaturbate": conn}, stop))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 3.0
        while len(calls) < 2 and loop.time() < deadline:
            await asyncio.sleep(0.02)
        stop.set()
        await asyncio.wait_for(task, 2.0)
        hold.cancel()
        await asyncio.gather(hold, return_exceptions=True)
        assert len(calls) >= 2
        assert conn.viewer_counts["cb1"] >= 102

    asyncio.run(run())
