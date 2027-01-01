"""CamSoda: página con __PRELOADED_STATE__, huella de navegador, fallback y motivos."""
import asyncio
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

import platforms.base as base_module
import platforms.camsoda as camsoda
from platforms.base import RateLimited, TransientPlatformError
from platforms.camsoda import CamSodaPlatform

MASTER = (
    "https://streaming-edge-front.livemediahost.com/edge3-ild/"
    "cam_obs/modelo-flu_v1/index.m3u8"
    "?multitrack=true&filter=tracks:v4v3v2v1&token=tok-123"
)


@pytest.fixture(autouse=True)
def _fake_network(monkeypatch):
    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(camsoda, "safe_remote_url", fake_safe)
    monkeypatch.setattr(camsoda._HostThrottle, "wait", classmethod(no_wait))
    camsoda._HostThrottle._state.clear()
    yield
    camsoda._HostThrottle._state.clear()


class _BrowserResponse:
    def __init__(self, status: int = 200, body: bytes | str = b"", headers: dict | None = None):
        self.status_code = status
        self.content = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.headers = dict(headers or {})


class _FakeBrowser:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if not self.responses:
            raise AssertionError(f"petición inesperada: {url}")
        return self.responses.pop(0)


class _ApiResp:
    def __init__(self, status: int = 200, data: dict | None = None, headers: dict | None = None):
        self.status = status
        self.data = data or {}
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self.data


class _ApiSession:
    def __init__(self, resp: _ApiResp | None = None):
        self.resp = resp or _ApiResp(500)
        self.calls = []

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        self.calls.append((url, headers))
        return self.resp


def _plat(page_responses, api_resp: _ApiResp | None = None):
    browser = _FakeBrowser(page_responses)
    session = _ApiSession(api_resp)
    platform = CamSodaPlatform(session, {})
    platform._browser_session = browser
    return platform, session, browser


def _state_page(room: dict, user: str = "modelo") -> _BrowserResponse:
    state = {"chatRoom": {"roomByUsername": {user: room}}}
    # Escapes JSON válidos como los de la página real (\/ y unicode).
    payload = json.dumps(state, ensure_ascii=False).replace("/", "\\/")
    html = (
        '<html><body><script type="application/json" id="__PRELOADED_STATE__">'
        f"{payload}</script></body></html>"
    )
    return _BrowserResponse(200, html)


def _online_room(**stream_overrides) -> dict:
    stream = {
        "status": "online",
        "stream_name": "cam_obs/modelo-flu",
        "edge_servers": [
            "streaming-edge-front.livemediahost.com/edge3-ild",
            "streaming-edge-front.livemediahost.com/edge3-cod",
        ],
        "token": "tok-123",
        "width": 1920,
        "height": 1080,
    }
    stream.update(stream_overrides)
    return {"mode": "public", "username": "modelo", "stream": stream}


def test_camsoda_pagina_online_construye_master_y_no_usa_api_aiohttp():
    p, session, browser = _plat([_state_page(_online_room())], _ApiResp(403))
    url = asyncio.run(p.get_stream_url("Modelo"))
    assert url == MASTER
    assert session.calls == []
    assert p.unrecordable == {}
    assert browser.calls[0][0] == "https://www.camsoda.com/es/Modelo"
    assert browser.calls[0][1]["allow_redirects"] is False


def test_camsoda_estado_tambien_admite_url_explicita_del_stream():
    room = _online_room()
    room["stream"]["master_url"] = (
        "https://streaming-edge-front.livemediahost.com/live/master.m3u8?foo=1"
    )
    p, session, _ = _plat([_state_page(room)])
    url = asyncio.run(p.get_stream_url("Modelo"))
    assert url == (
        "https://streaming-edge-front.livemediahost.com/live/master.m3u8"
        "?foo=1&token=tok-123"
    )
    assert session.calls == []


@pytest.mark.parametrize("status", ["online", "public", "1", "true"])
def test_camsoda_estado_publico_acepta_estados_legacy(status):
    room = _online_room(status=status)
    p, session, _ = _plat([_state_page(room)])
    assert asyncio.run(p.get_stream_url("Modelo")) == MASTER
    assert session.calls == []
    assert p.unrecordable == {}


@pytest.mark.parametrize("where", ["room", "stream"])
def test_camsoda_estado_guarda_espectadores(where):
    room = _online_room()
    if where == "room":
        room["viewers"] = 42
    else:
        room["stream"]["viewers"] = 42
    p, _, _ = _plat([_state_page(room)])
    assert asyncio.run(p.get_stream_url("Modelo")) == MASTER
    assert p.viewer_counts["modelo"] == 42


def test_camsoda_estado_sin_espectadores_no_conserva_valor_anterior():
    p, _, _ = _plat([_state_page(_online_room())])
    p.viewer_counts["modelo"] = 99
    assert asyncio.run(p.get_stream_url("Modelo")) == MASTER
    assert "modelo" not in p.viewer_counts


def test_camsoda_bloqueo_previo_se_limpia_con_404_posterior():
    p, _, _ = _plat([
        _BrowserResponse(403, "<html>forbidden</html>"),
        _BrowserResponse(404, "<html>not found</html>"),
    ])
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert p.unrecordable["modelo"] == camsoda._BLOCKED_REASON
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert "modelo" not in p.unrecordable


@pytest.mark.parametrize("api_status", [403, 404])
def test_camsoda_bloqueo_previo_se_limpia_en_fallback_legacy(api_status):
    p, _, _ = _plat(
        [_BrowserResponse(200, "<html><body>sin estado</body></html>")],
        _ApiResp(api_status),
    )
    p.unrecordable["modelo"] = camsoda._BLOCKED_REASON
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert "modelo" not in p.unrecordable


def test_camsoda_codifica_usuario_token_y_normaliza_edge_con_esquema():
    room = _online_room(
        stream_name="cam_obs/Ana María-flu",
        edge_servers=["https://edge1.livemediahost.com/edge1/"],
        token="a+b/c=d",
    )
    p, session, browser = _plat([_state_page(room, user="ana maría")])
    url = asyncio.run(p.get_stream_url("Ana María"))
    assert url == (
        "https://edge1.livemediahost.com/edge1/cam_obs/Ana%20Mar%C3%ADa-flu_v1/index.m3u8"
        "?multitrack=true&filter=tracks:v4v3v2v1&token=a%2Bb%2Fc%3Dd"
    )
    assert browser.calls[0][0] == "https://www.camsoda.com/es/Ana%20Mar%C3%ADa"
    assert session.calls == []


@pytest.mark.parametrize("stream", [
    {"url": "https://attacker.example/colecta", "token": "tok-secreto"},
    {"master_url": "https://attacker.example/live.m3u8", "token": "tok-secreto"},
    {"url": "http://streaming-edge-front.livemediahost.com/edge/live.m3u8",
     "token": "tok-secreto"},
    {"url": "https://evil.livemediahost.com.attacker.example/live.m3u8",
     "token": "tok-secreto"},
    {"url": "https://attacker.example@streaming-edge-front.livemediahost.com/live.m3u8",
     "token": "tok-secreto"},
    {"url": "https://streaming-edge-front.livemediahost.com:8443/live.m3u8",
     "token": "tok-secreto"},
    {"stream_name": "s", "edge_servers": ["evil.example"], "token": "tok-secreto"},
    {"stream_name": "s", "edge_servers": ["http://streaming-edge-front.livemediahost.com/edge"],
     "token": "tok-secreto"},
    {"stream_name": "s",
     "edge_servers": ["streaming-edge-front.livemediahost.com@evil.example/edge"],
     "token": "tok-secreto"},
    {"stream_name": "s",
     "edge_servers": ["streaming-edge-front.livemediahost.com:8443/edge"],
     "token": "tok-secreto"},
    {"stream_name": "s", "edge_servers": ["evil\\livemediahost.com/edge"],
     "token": "tok-secreto"},
    {"stream_name": "s", "edge_servers": ["evil.example/live.m3u8"],
     "token": "tok-secreto"},
])
def test_camsoda_build_master_url_rechaza_host_o_esquema_no_permitido(stream):
    assert camsoda._build_master_url(stream) is None


@pytest.mark.parametrize("stream", [
    {"url": "https://[bad", "token": "tok-secreto"},
    {"stream_name": "s", "edge_servers": ["https://[bad"], "token": "tok-secreto"},
    {"stream_name": "s", "edge_servers": ["https://[bad/live.m3u8"],
     "token": "tok-secreto"},
])
def test_camsoda_build_master_url_datos_mal_formados_devuelve_none(stream):
    assert camsoda._build_master_url(stream) is None


@pytest.mark.parametrize("overrides", [
    {"edge_servers": ["https://[bad"]},
    {"url": "https://[bad"},
    {"url": "https://attacker.example/colecta"},
])
def test_camsoda_estado_invalido_devuelve_none_sin_pedir_medios(overrides):
    room = _online_room(**overrides)
    p, session, browser = _plat([_state_page(room)])
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert session.calls == []
    assert len(browser.calls) == 1


def test_camsoda_estado_privado_y_offline():
    p, _, _ = _plat([_state_page({
        "mode": "private",
        "stream": {"status": "online", "stream_name": "s",
                   "edge_servers": ["edge.example"], "token": "t"},
    })])
    p.viewer_counts["modelo"] = 10
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert "privado" in p.unrecordable["modelo"]
    assert "modelo" not in p.viewer_counts

    p2, _, _ = _plat([_state_page({
        "mode": "public", "stream": {"status": "offline"},
    })])
    p2.unrecordable["modelo"] = "viejo"
    p2.viewer_counts["modelo"] = 50
    assert asyncio.run(p2.get_stream_url("Modelo")) is None
    assert "modelo" not in p2.viewer_counts
    assert "modelo" not in p2.unrecordable


@pytest.mark.parametrize("status,body", [
    (403, "<html><title>Just a moment...</title></html>"),
    (200, "<html><title>Just a moment...</title><script>__cf_chl</script></html>"),
])
def test_camsoda_bloqueo_real_del_navegador_mensaje_honesto(status, body):
    p, session, _ = _plat([_BrowserResponse(status, body)])
    p.viewer_counts["modelo"] = 12
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    reason = p.unrecordable["modelo"]
    assert "Cloudflare" in reason
    assert "bloquea el acceso automático" not in reason
    assert "modelo" not in p.viewer_counts
    assert session.calls == []


def test_camsoda_fallback_api_403_no_marca_bloqueo_y_404_limpio():
    p, session, _ = _plat(
        [_BrowserResponse(200, "<html><body>sin estado</body></html>")],
        _ApiResp(403),
    )
    p.viewer_counts["modelo"] = 12
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert "modelo" not in p.unrecordable
    assert "modelo" not in p.viewer_counts
    assert session.calls[0][0] == "https://www.camsoda.com/api/v1/video/rtmp/Modelo"

    p2, session2, _ = _plat(
        [_BrowserResponse(200, "<html><body>sin estado</body></html>")],
        _ApiResp(404),
    )
    assert asyncio.run(p2.get_stream_url("Modelo")) is None
    assert "modelo" not in p2.unrecordable
    assert len(session2.calls) == 1


@pytest.mark.parametrize("edge,token,expected", [
    ("https://edge.example/live.m3u8?foo=1", "tok",
     "https://edge.example/live.m3u8?foo=1&token=tok"),
    ("https://edge.example/live.m3u8?token=viejo&foo=1", "nuevo",
     "https://edge.example/live.m3u8?token=viejo&foo=1"),
])
def test_camsoda_fallback_api_vieja_conserva_y_no_duplica_token(edge, token, expected):
    p, session, _ = _plat(
        [_BrowserResponse(200, "<html><body>sin estado</body></html>")],
        _ApiResp(200, {
            "status": "public", "stream_name": "s", "token": token,
            "edge_servers": [edge],
        }),
    )
    assert asyncio.run(p.get_stream_url("Modelo")) == expected
    assert len(session.calls) == 1


def test_camsoda_fallback_legacy_codifica_usuario_en_api_y_referer():
    p, session, browser = _plat(
        [_BrowserResponse(200, "<html><body>sin estado</body></html>")],
        _ApiResp(404),
    )
    assert asyncio.run(p.get_stream_url("Ana María")) is None
    url, headers = session.calls[0]
    assert url == "https://www.camsoda.com/api/v1/video/rtmp/Ana%20Mar%C3%ADa"
    assert headers["Referer"] == "https://www.camsoda.com/Ana%20Mar%C3%ADa"
    assert browser.calls[0][0] == "https://www.camsoda.com/es/Ana%20Mar%C3%ADa"


def test_camsoda_fallback_legacy_429_activa_enfriamiento_compartido():
    p, session, browser = _plat(
        [_BrowserResponse(200, "<html><body>sin estado</body></html>")],
        _ApiResp(429, headers={"Retry-After": "20"}),
    )

    async def run():
        try:
            await p.get_stream_url("Modelo")
        except RateLimited as exc:
            assert exc.retry_after == 20
        else:
            raise AssertionError("429 debe lanzar RateLimited")
        try:
            await p.get_stream_url("Modelo")
        except RateLimited:
            pass
        else:
            raise AssertionError("el enfriamiento evita la segunda petición")
        assert len(session.calls) == 1
        assert len(browser.calls) == 1

    asyncio.run(run())


def test_camsoda_fallback_legacy_5xx_es_transitorio_y_conserva_motivo():
    p, session, _ = _plat(
        [_BrowserResponse(200, "<html><body>sin estado</body></html>")],
        _ApiResp(503),
    )
    p.unrecordable["modelo"] = "motivo previo"
    try:
        asyncio.run(p.get_stream_url("Modelo"))
    except TransientPlatformError:
        pass
    else:
        raise AssertionError("5xx debe ser un fallo pasajero")
    assert p.unrecordable["modelo"] == "motivo previo"
    assert len(session.calls) == 1


def test_camsoda_espacia_peticiones_con_prioridad(monkeypatch):
    waits = []

    async def fake_wait(cls, host, min_interval, priority=0):
        waits.append((host, min_interval, priority))

    monkeypatch.setattr(camsoda._HostThrottle, "wait", classmethod(fake_wait))
    p, session, _ = _plat([_state_page(_online_room())])
    assert asyncio.run(p.get_stream_url("Modelo")) == MASTER
    assert waits == [("www.camsoda.com", 0.4, 10)]
    assert session.calls == []


def test_camsoda_429_activa_enfriamiento_compartido():
    p, session, browser = _plat([_BrowserResponse(429, headers={"Retry-After": "20"})])

    async def run():
        try:
            await p.get_stream_url("Modelo")
        except RateLimited as exc:
            assert exc.retry_after == 20
        else:
            raise AssertionError("429 debe lanzar RateLimited")
        try:
            await p.get_stream_url("Modelo")
        except RateLimited:
            pass
        else:
            raise AssertionError("el enfriamiento evita la segunda petición")
        assert len(browser.calls) == 1
        assert session.calls == []

    asyncio.run(run())


def test_camsoda_5xx_es_pasajero_y_conserva_motivo_previo():
    p, _, _ = _plat([_BrowserResponse(503, "error")])
    p.unrecordable["modelo"] = "motivo previo"
    try:
        asyncio.run(p.get_stream_url("Modelo"))
    except TransientPlatformError:
        pass
    else:
        raise AssertionError("5xx debe ser un fallo pasajero")
    assert p.unrecordable["modelo"] == "motivo previo"


def test_camsoda_medios_se_piden_con_cliente_de_navegador(monkeypatch):
    calls = []

    async def fake_safe(url: str) -> bool:
        return True

    async def fake_safe_browser_get(browser, url, **kwargs):
        calls.append((browser, url, kwargs))
        return SimpleNamespace(
            status_code=200,
            headers={"content-type": "application/vnd.apple.mpegurl"},
            content=b"#EXTM3U\n",
        )

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)
    monkeypatch.setattr(base_module, "SyncBrowserSession", None)
    monkeypatch.setattr(base_module, "safe_browser_get", fake_safe_browser_get)

    session = _ApiSession()
    p = CamSodaPlatform(session, {})
    sentinel = object()
    p._browser_session = sentinel
    assert p.media_needs_browser_tls is True

    status, content_type, body = asyncio.run(
        p._media_fetch("https://cdn.example/live.m3u8")
    )
    assert (status, content_type, body) == (
        200, "application/vnd.apple.mpegurl", b"#EXTM3U\n")
    assert calls and calls[0][0] is sentinel
    assert calls[0][1] == "https://cdn.example/live.m3u8"
    assert session.calls == []
