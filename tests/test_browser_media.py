import asyncio

import platforms.base as base_module
from platforms.base import BasePlatform
from platforms.chaturbate import ChaturbatePlatform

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

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers, timeout))
        return self.response


class _BrowserResp:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self.headers = {"content-type": "application/vnd.apple.mpegurl"}
        self.content = body


class _BrowserSession:
    instances = []

    def __init__(self, **options):
        self.options = options
        self.calls = []
        _BrowserSession.instances.append(self)

    async def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers, timeout))
        return _BrowserResp(200, MASTER.encode())


class _Plain(BasePlatform):
    async def get_stream_url(self, username: str) -> str | None:
        return None


def test_chaturbate_pide_los_medios_con_huella_de_navegador(monkeypatch):
    _BrowserSession.instances.clear()
    monkeypatch.setattr(base_module, "BrowserSession", _BrowserSession)
    plat = ChaturbatePlatform(_AiohttpSession(), {"proxy_url": "http://proxy:8080"})

    status, _, body = asyncio.run(plat._media_fetch("https://edge.example/master.m3u8"))

    assert status == 200
    assert body.startswith(b"#EXTM3U")
    session = _BrowserSession.instances[0]
    assert session.options["impersonate"] == "chrome"
    assert session.options["proxy"] == "http://proxy:8080"
    # La sesión se reutiliza para no repetir el saludo TLS en cada segmento
    asyncio.run(plat._media_fetch("https://edge.example/seg.mp4"))
    assert len(_BrowserSession.instances) == 1


def test_chaturbate_resuelve_la_lista_maestra_con_el_navegador(monkeypatch):
    _BrowserSession.instances.clear()
    monkeypatch.setattr(base_module, "BrowserSession", _BrowserSession)
    plat = ChaturbatePlatform(_AiohttpSession(), {})

    url, audio = asyncio.run(plat._resolve_playlists("https://edge.example/master.m3u8"))

    assert url == "https://edge.example/720/index.m3u8"
    assert audio is None
    assert plat.last_resolve_ok is True
    assert [v["height"] for v in plat.last_master_variants] == [720, 360]


def test_una_plataforma_normal_sigue_usando_aiohttp(monkeypatch):
    _BrowserSession.instances.clear()
    monkeypatch.setattr(base_module, "BrowserSession", _BrowserSession)
    session = _AiohttpSession(_AiohttpResp(200, b"#EXTM3U\n"))
    plat = _Plain(session, {})

    status, _, body = asyncio.run(plat._media_fetch("https://cdn.example/live.m3u8"))

    assert status == 200
    assert body == b"#EXTM3U\n"
    assert session.calls
    assert _BrowserSession.instances == []

def test_los_dns_configurados_se_pasan_a_la_sesion(monkeypatch):
    _BrowserSession.instances.clear()
    monkeypatch.setattr(base_module, "BrowserSession", _BrowserSession)
    plat = ChaturbatePlatform(_AiohttpSession(), {"dns_servers": "1.1.1.1, 9.9.9.9"})
    asyncio.run(plat._media_fetch("https://edge.example/master.m3u8"))
    assert _BrowserSession.instances[0].options["dns"] == ["1.1.1.1", "9.9.9.9"]


def test_sin_dns_configurados_se_usan_los_del_sistema(monkeypatch):
    _BrowserSession.instances.clear()
    monkeypatch.setattr(base_module, "BrowserSession", _BrowserSession)
    plat = ChaturbatePlatform(_AiohttpSession(), {})
    asyncio.run(plat._media_fetch("https://edge.example/master.m3u8"))
    assert "dns" not in _BrowserSession.instances[0].options
