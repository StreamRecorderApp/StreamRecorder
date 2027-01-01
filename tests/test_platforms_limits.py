"""AmateurTV (caché de cifrado/cache de espectadores/429) y posts de Stripchat."""
import asyncio
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

import platforms.amateurtv as amateurtv
from core import posts
from platforms.amateurtv import AmateurTVPlatform
from platforms.base import RateLimited


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(amateurtv, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)


class _Resp:
    def __init__(self, status: int, data: dict | None = None, headers: dict | None = None):
        self.status = status
        self.data = data or {}
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self.data


class _UrlSession:
    def __init__(self, mapping: dict):
        self.mapping = mapping
        self.urls: list[str] = []

    def get(self, url, *args, **kwargs):
        self.urls.append(url)
        return self.mapping.get(url, _Resp(404))


def test_is_encrypted_cachea_por_lista_e_ignora_token_rotatorio():
    p = AmateurTVPlatform(_UrlSession({}), {})
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return '#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="k"\n'

    p._fetch_text = fake_fetch

    async def run():
        first = await p._is_encrypted("https://edge.example/live/master.m3u8?token=1")
        second = await p._is_encrypted("https://edge.example/live/master.m3u8?token=2")
        other = await p._is_encrypted("https://edge.example/live/other.m3u8")
        assert first is True and second is True and other is True
        assert calls == ["https://edge.example/live/master.m3u8?token=1",
                         "https://edge.example/live/other.m3u8"]

    asyncio.run(run())


def test_is_encrypted_no_cachea_fallos_de_red():
    p = AmateurTVPlatform(_UrlSession({}), {})
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return None

    p._fetch_text = fake_fetch

    async def run():
        assert await p._is_encrypted("https://edge.example/live.m3u8") is None
        assert await p._is_encrypted("https://edge.example/live.m3u8") is None

    asyncio.run(run())
    assert len(calls) == 2


def test_amateurtv_salta_cache_si_la_ficha_ya_trae_espectadores(monkeypatch):
    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(amateurtv._HostThrottle, "wait", classmethod(no_wait))
    show_url = "https://www.amateur.tv/v3/readmodel/show/Modelo/es"
    cache_url = "https://www.amateur.tv/v3/readmodel/cache/show/Modelo/es"
    playlist = "https://edge.example/live.m3u8"
    session = _UrlSession({
        show_url: _Resp(200, {
            "status": "online", "isPublic": True, "piece": "hls",
            "viewers": {"totalNumber": 42},
            "videoTechnologies": {"hls": playlist},
        }),
        cache_url: _Resp(200, {"viewers": {"totalNumber": 99}}),
    })
    p = AmateurTVPlatform(session, {})

    async def fake_fetch_text(url):
        return "#EXTM3U\n#EXTINF:2,\nseg.ts\n"

    p._fetch_text = fake_fetch_text
    assert asyncio.run(p.get_stream_url("Modelo")) == playlist
    assert cache_url not in session.urls
    assert p.viewer_counts["modelo"] == 42


def test_amateurtv_cache_endpoint_se_pide_como_mucho_una_vez_por_minuto(monkeypatch):
    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(amateurtv._HostThrottle, "wait", classmethod(no_wait))
    show_url = "https://www.amateur.tv/v3/readmodel/show/Modelo/es"
    cache_url = "https://www.amateur.tv/v3/readmodel/cache/show/Modelo/es"
    playlist = "https://edge.example/live.m3u8"
    show_resp = _Resp(200, {
        "status": "online", "isPublic": True, "piece": "hls",
        "videoTechnologies": {"hls": playlist},
    })
    session = _UrlSession({
        show_url: show_resp,
        cache_url: _Resp(200, {"viewers": {"totalNumber": 7}}),
    })
    p = AmateurTVPlatform(session, {})

    async def fake_fetch_text(url):
        return "#EXTM3U\n#EXTINF:2,\nseg.ts\n"

    p._fetch_text = fake_fetch_text

    async def run():
        assert await p.get_stream_url("Modelo") == playlist
        assert await p.get_stream_url("Modelo") == playlist

    asyncio.run(run())
    assert session.urls.count(cache_url) == 1
    assert p.viewer_counts["modelo"] == 7


def test_amateurtv_429_activa_enfriamiento_y_no_reintenta_con_navegador(monkeypatch):
    calls = []

    async def no_wait(cls, host, min_interval, priority=0):
        calls.append(("wait", host, min_interval, priority))

    monkeypatch.setattr(amateurtv._HostThrottle, "wait", classmethod(no_wait))
    p = AmateurTVPlatform(_UrlSession({
        "https://www.amateur.tv/v3/readmodel/show/Modelo/es":
            _Resp(429, headers={"Retry-After": "12"}),
    }), {})
    browser_calls = []

    async def fake_browser(*args, **kwargs):
        browser_calls.append(args)
        return 200, "application/json", b"{}"

    monkeypatch.setattr(p, "_browser_fetch", fake_browser)

    async def run():
        try:
            await p.get_stream_url("Modelo")
        except RateLimited as exc:
            assert exc.retry_after == 12
        else:
            raise AssertionError("429 debe lanzar RateLimited")
        try:
            await p.get_stream_url("Modelo")
        except RateLimited:
            pass
        else:
            raise AssertionError("el enfriamiento debe evitar la petición")
        amateurtv._HostThrottle._state.clear()

    asyncio.run(run())
    assert browser_calls == []
    assert len(calls) == 1


class _JsonResp:
    def __init__(self, status: int, payload=None, headers: dict | None = None):
        self.status = status
        self.payload = payload
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_stripchat_posts_limita_las_peticiones_a_la_api(monkeypatch):
    waits = []

    async def fake_wait(cls, host, min_interval, priority=0):
        waits.append((host, min_interval, priority))

    monkeypatch.setattr(posts._HostThrottle, "wait", classmethod(fake_wait))
    calls = []

    class Session:
        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            calls.append(url)
            if "/api/front/users/user-ids/" in url:
                return _JsonResp(200, {"id": 7})
            if url.endswith("/profile"):
                return _JsonResp(200, {"item": {"avatarUrl": "https://cdn/av.jpg"}})
            if "/albums?" in url:
                return _JsonResp(200, {"albums": []})
            if "/videos?" in url:
                return _JsonResp(200, {"videos": []})
            return _JsonResp(404, {})

    conn = SimpleNamespace(session=Session(), headers={})
    res = asyncio.run(posts._fetch_stripchat(conn, "Modelo"))
    assert res["ok"] is True
    assert len(calls) == 4
    assert waits == [("es.stripchat.com", 0.4, 0)] * 4


def test_stripchat_posts_429_activa_enfriamiento_sin_navegador():
    calls = []

    class Session:
        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            calls.append(url)
            return _JsonResp(429, headers={"Retry-After": "15"})

    async def forbidden_browser(*args, **kwargs):
        raise AssertionError("no debe usar el navegador ante un 429")

    conn = SimpleNamespace(session=Session(), headers={}, _browser_fetch=forbidden_browser)

    async def run():
        try:
            await posts._fetch_stripchat(conn, "Modelo")
        except RateLimited as exc:
            assert exc.retry_after == 15
        else:
            raise AssertionError("429 debe propagar RateLimited")
        try:
            await posts._fetch_stripchat(conn, "Modelo")
        except RateLimited:
            pass
        else:
            raise AssertionError("el enfriamiento evita la segunda petición")
        assert len(calls) == 1
        posts._HostThrottle._state.clear()

    asyncio.run(run())


def test_amateurtv_cache_endpoint_funciona_con_monotonic_pequeno(monkeypatch):
    """En un contenedor/runner recién arrancado time.monotonic() puede ser < TTL."""
    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(amateurtv._HostThrottle, "wait", classmethod(no_wait))
    monkeypatch.setattr(amateurtv.time, "monotonic", lambda: 5.0)
    show_url = "https://www.amateur.tv/v3/readmodel/show/Modelo/es"
    cache_url = "https://www.amateur.tv/v3/readmodel/cache/show/Modelo/es"
    playlist = "https://edge.example/live.m3u8"
    session = _UrlSession({
        show_url: _Resp(200, {
            "status": "online", "isPublic": True, "piece": "hls",
            "videoTechnologies": {"hls": playlist},
        }),
        cache_url: _Resp(200, {"viewers": {"totalNumber": 7}}),
    })
    p = AmateurTVPlatform(session, {})

    async def fake_fetch_text(url):
        return "#EXTM3U\n#EXTINF:2,\nseg.ts\n"

    p._fetch_text = fake_fetch_text
    assert asyncio.run(p.get_stream_url("Modelo")) == playlist
    assert session.urls.count(cache_url) == 1
    assert p.viewer_counts["modelo"] == 7
