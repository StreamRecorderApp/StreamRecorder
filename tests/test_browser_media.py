import asyncio
import threading
from urllib.parse import urlsplit

import pytest

import platforms.base as base_module
from platforms.base import BasePlatform
from platforms.chaturbate import ChaturbatePlatform


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    """Los dominios .example de los tests no resuelven por DNS: se dan por públicos."""
    async def fake_safe(url: str) -> bool:
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            return False
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)
    import platforms.stripchat as stripchat_module
    monkeypatch.setattr(stripchat_module, "safe_remote_url", fake_safe)

MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360
360/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720
720/index.m3u8
"""


class _AiohttpResp:
    def __init__(self, status, body, content_type="application/vnd.apple.mpegurl"):
        self.status = status
        self.content_type = content_type
        self._body = body

    async def read(self):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _AiohttpSession:
    def __init__(self, response=None):
        self.response = response or _AiohttpResp(200, b"")
        self.calls = []

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        self.calls.append((url, headers, timeout))
        return self.response


class _SyncResp:
    def __init__(self, status_code, body, content_type="application/vnd.apple.mpegurl"):
        self.status_code = status_code
        self.headers = {"content-type": content_type}
        self.content = body


def _fake_sync_session(monkeypatch, body=MASTER, status=200):
    class FakeSession:
        instances = []
        threads = []

        def __init__(self, **options):
            self.options = options
            self.calls = []
            FakeSession.instances.append(self)

        def get(self, url, headers=None, timeout=None, **kwargs):
            self.calls.append((url, headers, timeout))
            FakeSession.threads.append(threading.current_thread().name)
            return _SyncResp(status, body.encode() if isinstance(body, str) else body)

        def close(self):
            pass

    monkeypatch.setattr(base_module, "SyncBrowserSession", FakeSession)
    return FakeSession


class _Plain(BasePlatform):
    async def get_stream_url(self, username: str) -> str | None:
        return None


def test_chaturbate_pide_los_medios_con_huella_de_navegador_en_otro_hilo(monkeypatch):
    fake = _fake_sync_session(monkeypatch)
    plat = ChaturbatePlatform(_AiohttpSession(), {"proxy_url": "http://proxy:8080"})

    status, _, body = asyncio.run(plat._media_fetch("https://edge.example/master.m3u8"))

    assert status == 200
    assert body.startswith(b"#EXTM3U")
    assert fake.instances
    session = fake.instances[0]
    assert session.options["impersonate"] == "chrome"
    assert session.options["proxy"] == "http://proxy:8080"
    # La descarga no puede correr en el hilo del bucle: un TLS pesado bloqueaba al resto
    assert all(not t.startswith("MainThread") for t in fake.threads)
    assert fake.threads[0].startswith("media-")

    asyncio.run(plat._media_fetch("https://edge.example/seg.mp4"))
    assert len(fake.threads) == 2


def test_chaturbate_resuelve_la_lista_maestra_con_el_navegador(monkeypatch):
    _fake_sync_session(monkeypatch)
    plat = ChaturbatePlatform(_AiohttpSession(), {})

    url, audio = asyncio.run(plat._resolve_playlists("https://edge.example/master.m3u8"))

    assert url == "https://edge.example/720/index.m3u8"
    assert audio is None
    assert plat.last_resolve_ok is True
    assert [v["height"] for v in plat.last_master_variants] == [720, 360]


def test_una_plataforma_normal_tambien_descarga_en_hilo(monkeypatch):
    fake = _fake_sync_session(monkeypatch, body=b"#EXTM3U\n")
    session = _AiohttpSession(_AiohttpResp(200, b"#EXTM3U\n"))
    plat = _Plain(session, {})

    status, _, body = asyncio.run(plat._media_fetch("https://cdn.example/live.m3u8"))

    assert status == 200
    assert body == b"#EXTM3U\n"
    # El medio ya no usa aiohttp en el bucle principal
    assert session.calls == []
    assert fake.instances


def test_los_dns_configurados_se_pasan_a_la_sesion(monkeypatch):
    fake = _fake_sync_session(monkeypatch)
    plat = ChaturbatePlatform(_AiohttpSession(), {"dns_servers": "1.1.1.1, 9.9.9.9"})
    asyncio.run(plat._media_fetch("https://edge.example/master.m3u8"))
    assert fake.instances[0].options["dns"] == ["1.1.1.1", "9.9.9.9"]


def test_sin_dns_configurados_se_usan_los_del_sistema(monkeypatch):
    fake = _fake_sync_session(monkeypatch)
    plat = ChaturbatePlatform(_AiohttpSession(), {})
    asyncio.run(plat._media_fetch("https://edge.example/master.m3u8"))
    assert "dns" not in fake.instances[0].options


def test_error_de_red_en_hilo_devuelve_status_cero_y_avisa(monkeypatch, capsys):
    class FailingSession:
        def __init__(self, **options):
            pass

        def get(self, url, headers=None, timeout=None, **kwargs):
            raise TimeoutError("agotado")

        def close(self):
            pass

    monkeypatch.setattr(base_module, "SyncBrowserSession", FailingSession)
    plat = _Plain(_AiohttpSession(), {})
    status, ctype, body = asyncio.run(plat._media_fetch("https://cdn.example/live.m3u8"))
    assert (status, ctype, body) == (0, "", b"")
    assert "error de red al pedir medios" in capsys.readouterr().out


def test_stripchat_limita_las_paginas_del_sondeo(monkeypatch):
    import platforms.stripchat as stripchat_module
    from platforms.stripchat import StripchatPlatform

    calls = []

    async def fake_wait(cls, host, min_interval, priority=0):
        calls.append((host, min_interval, priority))

    monkeypatch.setattr(stripchat_module._HostThrottle, "wait", classmethod(fake_wait))

    class Resp:
        status = 404

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class Session:
        def get(self, *args, **kwargs):
            return Resp()

    plat = StripchatPlatform(Session(), {})
    assert asyncio.run(plat.get_stream_url("Modelo")) is None
    assert calls == [("es.stripchat.com", 0.4, 10)]


def test_media_fetch_limita_la_espera_en_cola(monkeypatch):
    import time
    from concurrent.futures import Future
    import platforms.base as base_module
    from platforms.base import BasePlatform

    class HangingPool:
        def __init__(self):
            self.futures = []

        def submit(self, fn, *args, **kwargs):
            fut = Future()
            self.futures.append(fut)
            return fut

    class Plat(BasePlatform):
        def __init__(self):
            self.session = None
            self.settings = {}
            self.headers = {"User-Agent": "test"}

        async def get_stream_url(self, username):
            return None

    monkeypatch.setattr(base_module, "_MEDIA_SEGMENT_POOL", HangingPool())
    monkeypatch.setattr(base_module, "MEDIA_REQUEST_GRACE", 0.01)
    plat = Plat()
    t0 = time.monotonic()
    status, ctype, body = asyncio.run(
        plat._media_fetch("https://cdn.example/seg.mp4", timeout=0.02))
    assert time.monotonic() - t0 < 0.5
    assert (status, ctype, body) == (0, "", b"")
    assert base_module._MEDIA_SEGMENT_POOL.futures[0].cancelled()


def test_viewer_usa_pool_de_segmentos_aparte(monkeypatch):
    from concurrent.futures import Future
    import platforms.base as base_module
    from platforms.base import BasePlatform

    class Pool:
        def __init__(self):
            self.calls = 0

        def submit(self, fn, *args, **kwargs):
            self.calls += 1
            fut = Future()
            fut.set_result((200, "video/mp4", b"ok", ""))
            return fut

    class Plat(BasePlatform):
        def __init__(self):
            self.session = None
            self.settings = {}
            self.headers = {"User-Agent": "test"}

        async def get_stream_url(self, username):
            return None

    viewer_pool, recording_pool = Pool(), Pool()
    monkeypatch.setattr(base_module, "_MEDIA_VIEWER_SEGMENT_POOL", viewer_pool)
    monkeypatch.setattr(base_module, "_MEDIA_SEGMENT_POOL", recording_pool)
    status, _, body = asyncio.run(
        Plat()._media_fetch("https://cdn.example/seg.mp4", lane="viewer"))
    assert (status, body) == (200, b"ok")
    assert (viewer_pool.calls, recording_pool.calls) == (1, 0)


def test_stripchat_429_activa_enfriamiento_y_no_es_offline():
    import platforms.stripchat as stripchat_module
    from platforms.base import RateLimited
    from platforms.stripchat import StripchatPlatform

    class Resp:
        status = 429

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class Session:
        def __init__(self):
            self.calls = 0

        def get(self, *args, **kwargs):
            self.calls += 1
            return Resp()

    async def run():
        session = Session()
        plat = StripchatPlatform(session, {})
        for _ in range(2):
            try:
                await plat.get_stream_url("Modelo")
            except RateLimited:
                pass
            else:
                raise AssertionError("429 debe lanzar RateLimited")
        # El enfriamiento evita la segunda petición HTTP.
        assert session.calls == 1
        # Queda limpio el enfriamiento del host para no afectar a otros tests/llamadas.
        stripchat_module._HostThrottle._state.clear()

    asyncio.run(run())


def test_resolve_playlists_resultado_por_llamada_no_se_mezcla():
    import platforms.base as base_module
    from platforms.base import BasePlatform

    gate = None

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self.settings = {}
            self._mouflon_secret = None

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            if "slow" in url:
                await gate.wait()
                return 403, "text/plain", b""
            return 200, "application/vnd.apple.mpegurl", MASTER.encode()

    async def run():
        nonlocal gate
        gate = asyncio.Event()
        plat = Plat()
        slow = asyncio.create_task(plat._resolve_playlists("https://edge.example/slow.m3u8"))
        await asyncio.sleep(0)
        fast = await plat._resolve_playlists("https://edge.example/fast.m3u8")
        gate.set()
        bad = await slow
        return fast, bad

    fast, bad = asyncio.run(run())
    assert fast.ok and fast.video_url == "https://edge.example/720/index.m3u8"
    assert not bad.ok and bad.expired
    assert bad.video_url == "https://edge.example/slow.m3u8"


def test_resolve_playlists_no_mezcla_secreto_mouflon():
    import platforms.base as base_module
    from platforms.base import BasePlatform

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self.settings = {}
            self._mouflon_secret = None

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            if "uno" in url:
                txt = "#EXTM3U" + chr(10) + "#EXT-X-MOUFLON:PSCH:1:NTK9aqcLmNFMWrpQ" + chr(10)
            else:
                txt = "#EXTM3U" + chr(10) + "#EXT-X-MOUFLON:PSCH:1:test" + chr(10)
            return 200, "application/vnd.apple.mpegurl", txt.encode()

    async def run():
        plat = Plat()
        return await asyncio.gather(
            plat._resolve_playlists("https://edge.example/uno.m3u8"),
            plat._resolve_playlists("https://edge.example/dos.m3u8"),
        )

    uno, dos = asyncio.run(run())
    assert uno.ok and dos.ok
    assert uno.mouflon_secret == base_module.KNOWN_MOUFLON_KEYS["NTK9aqcLmNFMWrpQ"]
    assert dos.mouflon_secret == base_module.KNOWN_MOUFLON_KEYS["test"]


def test_media_fetch_rechaza_redireccion_a_red_local(monkeypatch):
    import platforms.base as base_module
    from platforms.base import BasePlatform

    calls = []

    class Resp:
        def __init__(self, status_code, body=b"", location=""):
            self.status_code = status_code
            self.headers = {"content-type": "application/vnd.apple.mpegurl",
                            "location": location}
            self.content = body

        def close(self):
            pass

    class Session:
        def __init__(self, **options):
            pass

        def get(self, url, headers=None, timeout=None, **kwargs):
            calls.append(url)
            if url.startswith("https://public.example"):
                return Resp(302, location="http://127.0.0.1/secret.m3u8")
            return Resp(200, b"#EXTM3U\\n")

        def close(self):
            pass

    class Plat(BasePlatform):
        def __init__(self):
            self.session = None
            self.settings = {}
            self.headers = {"User-Agent": "test"}

        async def get_stream_url(self, username):
            return None

    monkeypatch.setattr(base_module, "SyncBrowserSession", Session)
    status, _, body = asyncio.run(Plat()._media_fetch("https://public.example/master.m3u8"))
    assert (status, body) == (0, b"")
    assert calls == ["https://public.example/master.m3u8"]


def test_media_fetch_sigue_redireccion_publica_y_limita_tamano(monkeypatch):
    import platforms.base as base_module
    from platforms.base import BasePlatform

    calls = []

    class Resp:
        def __init__(self, status_code, body=b"", location=""):
            self.status_code = status_code
            self.headers = {"content-type": "video/mp4", "location": location}
            self.content = body

        def close(self):
            pass

    class Session:
        def __init__(self, **options):
            pass

        def get(self, url, headers=None, timeout=None, **kwargs):
            calls.append(url)
            if url.startswith("https://public.example"):
                return Resp(302, location="https://8.8.8.8/seg.mp4")
            return Resp(200, b"0123456789")

        def close(self):
            pass

    class Plat(BasePlatform):
        def __init__(self):
            self.session = None
            self.settings = {}
            self.headers = {"User-Agent": "test"}

        async def get_stream_url(self, username):
            return None

    monkeypatch.setattr(base_module, "SyncBrowserSession", Session)
    status, _, body = asyncio.run(Plat()._media_fetch("https://public.example/seg.mp4"))
    assert status == 200 and body == b"0123456789"
    assert len(calls) == 2 and calls[1].startswith("https://8.8.8.8/")

    # Un cuerpo de lista más grande que el tope se rechaza sin devolverlo.
    monkeypatch.setattr(base_module, "MAX_PLAYLIST_BYTES", 5)
    class Big(Session):
        def get(self, url, headers=None, timeout=None, **kwargs):
            return Resp(200, b"1234567890")
    monkeypatch.setattr(base_module, "SyncBrowserSession", Big)
    status, _, body = asyncio.run(Plat()._media_fetch("https://public.example/live.m3u8"))
    assert (status, body) == (0, b"")


def test_stripchat_privado_explica_motivo_y_limpia(monkeypatch):
    import platforms.stripchat as stripchat_module
    from platforms.stripchat import StripchatPlatform

    async def fake_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(stripchat_module._HostThrottle, "wait", classmethod(fake_wait))

    class Resp:
        def __init__(self, text):
            self.status = 200
            self._text = text

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def text(self, errors="ignore"):
            return self._text

    class Session:
        def __init__(self, text):
            self.text = text

        def get(self, *args, **kwargs):
            return Resp(self.text)

    private = '{"viewCamBase": {"model": {"status": "private", "isLive": true, "streamName": "123"}}}'
    plat = StripchatPlatform(Session(private), {})
    assert asyncio.run(plat.get_stream_url("Modelo")) is None
    assert "privado" in plat.unrecordable["modelo"]

    offline = '{"viewCamBase": {"model": {"status": "offline", "isLive": false}}}'
    plat.session = Session(offline)
    assert asyncio.run(plat.get_stream_url("Modelo")) is None
    assert "modelo" not in plat.unrecordable
