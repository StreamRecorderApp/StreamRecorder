import asyncio

from main import offline_backoff


def test_offline_backoff_crece_y_se_capa():
    assert offline_backoff(30, 1) == 30
    assert offline_backoff(30, 2) == 60
    assert offline_backoff(30, 3) == 120
    assert offline_backoff(30, 4) == 240
    assert offline_backoff(30, 5) == 300
    assert offline_backoff(30, 20) == 300
    assert offline_backoff(5, 1) == 30  # nunca menos de 30 s


def test_chaturbate_prioridad_alta_pasa_delante_de_tareas_de_fondo():
    import platforms.base as base_module

    async def run():
        host = "throttle-test-priority"
        throttle = base_module._HostThrottle
        await throttle.wait(host, 0.05, priority=10)  # ocupa el primer turno
        order = []

        async def waiter(name: str, prio: int):
            await throttle.wait(host, 0.05, priority=prio)
            order.append(name)

        low = asyncio.create_task(waiter("fondo", 0))
        await asyncio.sleep(0)
        high = asyncio.create_task(waiter("vigilancia", 10))
        await asyncio.gather(low, high)
        order.append("fin")
        return order

    order = asyncio.run(run())
    assert order.index("vigilancia") < order.index("fondo")


def test_peticion_de_fondo_no_se_queda_sin_turno(monkeypatch):
    import platforms.base as base_module

    async def run():
        host = "throttle-test-fair"
        throttle = base_module._HostThrottle
        monkeypatch.setattr(throttle, "FAIR_WAIT", 0.03)
        await throttle.wait(host, 0.06, priority=10)
        order = []

        async def waiter(name: str, prio: int):
            await throttle.wait(host, 0.06, priority=prio)
            order.append(name)

        low = asyncio.create_task(waiter("fondo", 0))
        await asyncio.sleep(0.035)  # ya lleva más de FAIR_WAIT esperando
        high = asyncio.create_task(waiter("vigilancia", 10))
        await asyncio.gather(low, high)
        order.append("fin")
        return order

    order = asyncio.run(run())
    assert order.index("fondo") < order.index("vigilancia")


def test_poll_loop_no_bloquea_un_platform_por_otro(tmp_path, monkeypatch):
    import asyncio
    import time
    from types import SimpleNamespace
    import main

    async def run():
        models = [{"platform": "Chaturbate", "username": "cb1"}] + [
            {"platform": "Stripchat", "username": f"s{i}"} for i in range(4)
        ]
        monkeypatch.setattr(main, "load_targets", lambda: models)

        class Store:
            def get_priority(self, key):
                return 1

            def get_settings(self, key):
                return {}

            def wants_notify(self, key):
                return False

        monkeypatch.setattr(main.models_store, "get_store", lambda: Store())
        events = []

        class Conn:
            def __init__(self, delay):
                self.delay = delay
                self.unrecordable = {}

            async def get_stream_url(self, user):
                events.append(("start", user))
                try:
                    await asyncio.sleep(self.delay)
                except asyncio.CancelledError:
                    raise
                events.append(("end", user))
                return None

        config = SimpleNamespace(
            data={
                "settings": {"check_interval_seconds": 30, "min_free_gb": 0,
                             "max_concurrent_recordings": 0},
                "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
            },
            reload=lambda: None,
        )
        mgr = main.SessionManager(asyncio.Queue())
        mgr.recording_enabled = True
        mgr.state = SimpleNamespace(focus_models=set(), in_focus=lambda key: True)
        connectors = {"chaturbate": Conn(5.0), "stripchat": Conn(0.01)}
        stop = asyncio.Event()
        task = asyncio.create_task(main.poll_loop(config, mgr, connectors, stop))
        await asyncio.sleep(0.12)
        stop.set()
        await asyncio.wait_for(task, 2.0)
        stripe_done = [u for kind, u in events if kind == "end" and u.startswith("s")]
        assert stripe_done == ["s0", "s1", "s2", "s3"]
        assert ("end", "cb1") not in events  # el lento no ha frenado a los demás

    asyncio.run(run())


def test_el_freno_no_se_bloquea_si_la_tarea_de_fondo_queda_obsoleta(monkeypatch):
    """Regresión: una tarea de fondo que pasa a ser prioritaria mientras el sondeo
    espera su turno no puede dejar dormidos a los dos."""
    import platforms.base as base_module

    async def run():
        host = "throttle-test-overdue"
        throttle = base_module._HostThrottle
        monkeypatch.setattr(throttle, "FAIR_WAIT", 0.08)
        await throttle.wait(host, 0.2, priority=10)  # ocupa el turno inicial
        order = []

        async def waiter(name: str, prio: int):
            await throttle.wait(host, 0.2, priority=prio)
            order.append(name)

        low = asyncio.create_task(waiter("fondo", 0))
        await asyncio.sleep(0.05)
        high = asyncio.create_task(waiter("vigilancia", 10))
        # Antes se quedaba colgado: el de fondo pasaba a ser prioritario por FAIR_WAIT
        # justo mientras el de vigilancia dormía hasta su siguiente turno.
        await asyncio.wait_for(asyncio.gather(low, high), timeout=1.5)
        return order

    order = asyncio.run(run())
    assert order == ["fondo", "vigilancia"]


def test_el_freno_respeta_el_enfriamiento_compartido():
    import platforms.base as base_module

    async def run():
        loop = asyncio.get_running_loop()
        host = "throttle-test-cooldown"
        base_module._HostThrottle.set_cooldown(host, 0.08)
        t0 = loop.time()
        await base_module._HostThrottle.wait(host, 0.01, priority=10)
        elapsed = loop.time() - t0
        assert elapsed >= 0.06
        assert base_module._HostThrottle.cooldown_remaining(host) == 0.0

    asyncio.run(run())


def test_check_target_transitorio_no_cuenta_como_offline(tmp_path):
    import time
    from types import SimpleNamespace
    import main
    from platforms.base import TransientPlatformError

    async def run():
        class Conn:
            headers = {}
            unrecordable = {}

            async def get_stream_url(self, user):
                raise TransientPlatformError("HTTP 503")

        cm = SimpleNamespace(data={
            "settings": {"check_interval_seconds": 30},
            "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
        })
        mgr = main.SessionManager(asyncio.Queue())
        mgr.recording_enabled = True
        mgr.state = SimpleNamespace(in_focus=lambda key: True, focus_models=set())
        await main._check_target(
            {"platform": "Chaturbate", "username": "Modelo"}, Conn(), cm, mgr,
            asyncio.Event(), 30)
        key = "chaturbate::modelo"
        assert key not in mgr.check_failures
        assert 10.0 <= mgr.check_backoff[key] - time.time() <= 35.0

    asyncio.run(run())


def test_check_target_timeout_es_transitorio_y_no_error(tmp_path, monkeypatch, capsys):
    import time
    from types import SimpleNamespace
    import main
    import asyncio as _asyncio

    class Store:
        def get_priority(self, key):
            return 1

        def get_settings(self, key):
            return {}

        def wants_notify(self, key):
            return False

    monkeypatch.setattr(main.models_store, "get_store", lambda: Store())

    async def run():
        class Conn:
            unrecordable = {}

            async def get_stream_url(self, user):
                raise _asyncio.TimeoutError()

        cm = SimpleNamespace(data={
            "settings": {"check_interval_seconds": 30},
            "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
        })
        mgr = main.SessionManager(_asyncio.Queue())
        mgr.recording_enabled = True
        mgr.state = SimpleNamespace(in_focus=lambda key: True, focus_models=set())
        t0 = time.time()
        await main._check_target(
            {"platform": "Chaturbate", "username": "Modelo"}, Conn(), cm, mgr,
            _asyncio.Event(), 30)
        return mgr, t0

    mgr, t0 = asyncio.run(run())
    out = capsys.readouterr().out
    assert "[!] Error comprobando" not in out
    assert "[aviso]" in out
    assert "tardó demasiado" in out
    key = "chaturbate::modelo"
    assert key not in mgr.check_failures
    assert 10.0 <= mgr.check_backoff[key] - t0 <= 65.0


def test_offline_backoff_chaturbate_adapta_por_modelos_y_prioridad():
    assert offline_backoff(30, 1) == 30  # resto de plataformas no cambia
    mid = offline_backoff(30, 1, platform="Chaturbate", model_count=20, priority=1)
    high = offline_backoff(30, 1, platform="Chaturbate", model_count=20, priority=2)
    low = offline_backoff(30, 1, platform="Chaturbate", model_count=20, priority=0)
    assert mid == 50.0  # 20 modelos * 2,5 s de barrido
    assert high < mid < low
    assert offline_backoff(30, 5, platform="Chaturbate", model_count=20, priority=1) == 600.0


def test_check_target_rate_limited_encierra_la_plataforma(tmp_path):
    import time
    from types import SimpleNamespace
    import main
    from platforms.base import RateLimited

    async def run():
        class Conn:
            unrecordable = {}

            async def get_stream_url(self, user):
                raise RateLimited("429", retry_after=45.0)

        cm = SimpleNamespace(data={
            "settings": {"check_interval_seconds": 30},
            "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
        })
        mgr = main.SessionManager(asyncio.Queue())
        mgr.recording_enabled = True
        mgr.state = SimpleNamespace(in_focus=lambda key: True, focus_models=set())
        t0 = time.time()
        await main._check_target(
            {"platform": "Chaturbate", "username": "Modelo"}, Conn(), cm, mgr,
            asyncio.Event(), 30)
        assert 40.0 <= mgr.platform_cooldown["chaturbate"] - t0 <= 50.0
        key = "chaturbate::modelo"
        assert 40.0 <= mgr.check_backoff[key] - t0 <= 50.0
        assert key not in mgr.check_failures

    asyncio.run(run())


def test_check_target_usa_backoff_adaptivo_de_chaturbate(monkeypatch, tmp_path):
    import asyncio
    import time
    from types import SimpleNamespace
    import main

    class Store:
        def get_priority(self, key):
            return 1

        def get_settings(self, key):
            return {}

        def wants_notify(self, key):
            return False

    monkeypatch.setattr(main.models_store, "get_store", lambda: Store())

    class Conn:
        unrecordable = {}

        async def get_stream_url(self, username):
            return None

    mgr = main.SessionManager(asyncio.Queue())
    mgr.recording_enabled = True
    mgr.state = SimpleNamespace(focus_models=set(), in_focus=lambda key: True)
    config = SimpleNamespace(data={
        "settings": {"check_interval_seconds": 30, "min_free_gb": 0,
                     "max_concurrent_recordings": 0},
        "paths": {"temp_dir": str(tmp_path), "output_dir": str(tmp_path)},
    })
    t0 = time.time()
    asyncio.run(main._check_target(
        {"username": "Ana", "platform": "Chaturbate"}, Conn(), config, mgr,
        asyncio.Event(), 30, platform_count=20,
    ))
    key = main.model_key("Chaturbate", "Ana")
    assert mgr.check_backoff[key] - t0 >= 45.0
