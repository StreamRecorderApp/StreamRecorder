"""Estado de AmateurTV: en privado, errores HTTP y listas que no se pueden leer."""
import asyncio
import json

import pytest

import platforms.base as base_module
import platforms.amateurtv as amateurtv_module
from platforms.amateurtv import AmateurTVPlatform


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    async def fake_safe(url: str) -> bool:
        return "127.0.0.1" not in url and "localhost" not in url

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)


class _Resp:
    def __init__(self, status: int, data: dict | None = None):
        self.status = status
        self.data = data or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self.data


class _Session:
    def __init__(self, resp=None, error: Exception | None = None):
        self.resp = resp
        self.error = error

    def get(self, *args, **kwargs):
        if self.error is not None:
            raise self.error
        return self.resp


class _BrowserResp:
    def __init__(self, status: int, data: dict):
        self.status_code = status
        self.headers = {"content-type": "application/json"}
        self.content = json.dumps(data).encode("utf-8")


class _BrowserSession:
    instances: list["_BrowserSession"] = []

    def __init__(self, **options):
        self.options = options
        self.calls: list[tuple] = []
        _BrowserSession.instances.append(self)

    async def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers, timeout))
        return _BrowserResp(200, {
            "status": "online", "isPublic": True, "piece": "easystream",
            "easystream": {"sub": "atvprod_5247726"},
        })


@pytest.fixture(autouse=True)
def _no_real_browser(monkeypatch):
    """Por defecto los tests no deben abrir una sesión curl_cffi real."""
    _BrowserSession.instances.clear()
    monkeypatch.setattr(base_module, "BrowserSession", None)


def _platform(resp=None, error=None) -> AmateurTVPlatform:
    return AmateurTVPlatform(_Session(resp, error), {})


def test_private_show_sets_reason_instead_of_offline():
    p = _platform(_Resp(200, {"status": "online", "isPublic": False}))
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) is None
    assert "privado" in p.unrecordable["redheaddoll22"]


def test_http_error_is_logged_once_and_explains_offline(capsys):
    p = _platform(_Resp(403))
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) is None
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) is None
    out = capsys.readouterr().out
    assert out.count("HTTP 403") == 1
    assert "Redheaddoll22" in out
    assert "redheaddoll22" not in p.unrecordable


def test_network_error_is_logged(capsys):
    p = _platform(error=TimeoutError("timeout"))
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) is None
    out = capsys.readouterr().out
    assert "No se pudo consultar AmateurTV" in out
    assert "TimeoutError" in out


def test_online_without_stream_url_sets_reason():
    p = _platform(_Resp(200, {"status": "online", "isPublic": True, "piece": "hls"}))
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) is None
    assert "no publicó un enlace" in p.unrecordable["redheaddoll22"]


def test_unreachable_playlist_is_not_reported_as_encrypted():
    p = _platform(_Resp(200, {
        "status": "online", "isPublic": True, "piece": "hls",
        "videoTechnologies": {"hls": "https://edge.example/live.m3u8"},
    }))

    async def no_playlist(url):
        return None

    p._fetch_text = no_playlist
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) is None
    assert "no se pudo leer" in p.unrecordable["redheaddoll22"]


def test_recordable_playlist_clears_previous_reason():
    p = _platform(_Resp(200, {
        "status": "online", "isPublic": True, "piece": "hls",
        "videoTechnologies": {"hls": "https://edge.example/live.m3u8"},
    }))
    p.unrecordable["redheaddoll22"] = "En directo, pero está en privado: no hay emisión pública que grabar"

    async def playlist(url):
        return "#EXTM3U\n#EXTINF:2,\nseg.ts\n"

    p._fetch_text = playlist
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) == "https://edge.example/live.m3u8"
    assert "redheaddoll22" not in p.unrecordable


def test_403_retries_with_browser_tls(monkeypatch):
    monkeypatch.setattr(base_module, "BrowserSession", _BrowserSession)
    p = _platform(_Resp(403))
    assert asyncio.run(p.get_stream_url("Redheaddoll22")) == "easystream://atvprod_5247726/Redheaddoll22"
    assert "redheaddoll22" not in p.unrecordable
    # se reutiliza una sola sesión de navegador (no se repite el saludo TLS en cada modelo)
    assert len(_BrowserSession.instances) == 1
    call_url, call_headers, _ = _BrowserSession.instances[0].calls[0]
    assert "Redheaddoll22" in call_url
    assert call_headers["Referer"] == "https://www.amateur.tv/Redheaddoll22"


def test_playlist_403_retries_with_browser_tls(monkeypatch):
    calls = []

    async def fake_browser(url, headers=None, timeout=20):
        calls.append(url)
        return 200, "application/vnd.apple.mpegurl", b"#EXTM3U\n#EXTINF:2,\nseg.ts\n"

    p = _platform(_Resp(403))
    monkeypatch.setattr(p, "_browser_fetch", fake_browser)
    assert asyncio.run(p._fetch_text("https://cdn.example/live.m3u8")).startswith("#EXTM3U")
    assert calls == ["https://cdn.example/live.m3u8"]


def test_remember_viewers_nested_total_number():
    from platforms.chaturbate import ChaturbatePlatform
    p = ChaturbatePlatform.__new__(ChaturbatePlatform)
    p.viewer_counts = {}
    p._remember_viewers("Ana", {"viewers": {"totalNumber": 1130}})
    assert p.viewer_counts["ana"] == 1130
    p._remember_viewers("Ana", {"viewers": {"totalNumber": 900}})
    assert p.viewer_counts["ana"] == 900
    p._remember_viewers("Ana", {"status": "offline"})
    assert "ana" not in p.viewer_counts
