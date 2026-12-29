"""Bucles de fondo del motor: media_loop, avatar_loop y recarga de configuración."""
import asyncio
from types import SimpleNamespace

import main


async def _run(coro, timeout=2.0):
    return await asyncio.wait_for(coro, timeout=timeout)


def test_media_loop_escanea_en_lote_y_reutiliza_la_lista(tmp_path, monkeypatch):
    models = [
        SimpleNamespace(key=f"chaturbate::m{i}", platform="Chaturbate", username=f"m{i}")
        for i in range(4)
    ]

    class Store:
        def reload_if_changed(self):
            pass

        def all(self):
            return list(models)

    monkeypatch.setattr(main.models_store, "get_store", lambda: Store())
    monkeypatch.setattr(main.profiles, "cached", lambda platform, user: None)
    monkeypatch.setattr(main.profiles, "media_wanted", lambda platform, user, prof: True)
    monkeypatch.setattr(main.profiles, "suggest_tags", lambda res: ["tag"])
    monkeypatch.setattr(main.auto_tags, "set_tags", lambda key, tags: None)
    monkeypatch.setattr(main, "MEDIA_LOOP_PACE", 0.0)

    scans = []
    real_pending = main._media_pending_models

    def counting_pending(model_list, now, retry):
        scans.append(len(model_list))
        return real_pending(model_list, now, retry)

    monkeypatch.setattr(main, "_media_pending_models", counting_pending)
    processed = []
    stop = asyncio.Event()

    async def fake_get_profile(connectors, platform, username, refresh=False):
        processed.append(f"{platform.lower()}::{username}")
        if len(processed) == len(models):
            stop.set()
        return {"ok": True, "media_pending": False}

    monkeypatch.setattr(main.profiles, "get_profile", fake_get_profile)

    asyncio.run(_run(main.media_loop({}, stop, interval_sec=999, initial_delay=0)))
    assert scans == [4]  # un solo escaneo para los cuatro modelos
    assert sorted(processed) == sorted(m.key for m in models)


def test_avatar_pending_ignora_plataformas_sin_perfil(tmp_path, monkeypatch):
    now = 1000.0
    monkeypatch.setattr(main.profiles, "avatar_file", lambda platform, user: None)
    monkeypatch.setattr(main.profiles, "avatar_is_generic", lambda platform, user: False)
    models = [
        SimpleNamespace(key="camsoda::u1", platform="CamSoda", username="u1"),
        SimpleNamespace(key="chaturbate::u2", platform="Chaturbate", username="u2"),
        SimpleNamespace(key="chaturbate::u4", platform="Chaturbate", username="u4"),
        SimpleNamespace(key="stripchat::u3", platform="Stripchat", username="u3"),
    ]
    pending = main._avatar_pending_models(models, now, {"chaturbate::u2": (1, now + 50)})
    assert [m.key for m in pending] == ["chaturbate::u4", "stripchat::u3"]


def test_poll_loop_recarga_config_con_limite_de_frecuencia(tmp_path):
    calls = []
    config = SimpleNamespace(
        data={
            "settings": {"check_interval_seconds": 30, "min_free_gb": 0},
            "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
        },
        reload=lambda: calls.append("reload"),
        reload_if_changed=lambda max_age=2.0: calls.append(("changed", max_age)),
    )
    mgr = main.SessionManager(asyncio.Queue())
    mgr.recording_enabled = False
    stop = asyncio.Event()

    async def run():
        task = asyncio.create_task(main.poll_loop(config, mgr, {}, stop))
        await asyncio.sleep(0.05)
        stop.set()
        await asyncio.wait_for(task, 2.0)

    asyncio.run(run())
    assert ("changed", 1.0) in calls
    assert "reload" not in calls


def test_load_targets_reutiliza_la_lista_hasta_que_cambia_la_base(monkeypatch):
    class Model:
        def __init__(self, username):
            self.platform = "Chaturbate"
            self.username = username

        def to_target(self):
            return {"platform": self.platform, "username": self.username}

    class Store:
        def __init__(self):
            self.items = [Model("uno")]
            self.revision = 1
            self.reloads = 0

        def reload_if_changed(self):
            self.reloads += 1

        def enabled(self):
            return list(self.items)

    store = Store()
    monkeypatch.setattr(main.models_store, "get_store", lambda: store)
    first = main.load_targets()
    second = main.load_targets()
    assert first is second
    assert main._platform_counts(first) == {"chaturbate": 1}
    store.items.append(Model("dos"))
    assert main.load_targets() is first  # sin cambiar la revisión se reutiliza
    store.revision += 1
    third = main.load_targets()
    assert [m["username"] for m in third] == ["uno", "dos"]
    assert main._platform_counts(third) == {"chaturbate": 2}
    assert store.reloads == 4
