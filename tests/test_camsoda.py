"""CamSoda: espaciado, 429, estado, query del token y usuario en la URL."""
import asyncio
from urllib.parse import urlsplit

import pytest

import platforms.camsoda as camsoda
from platforms.base import RateLimited, TransientPlatformError
from platforms.camsoda import CamSodaPlatform


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(camsoda, "safe_remote_url", fake_safe)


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


class _Session:
    def __init__(self, resp):
        self.resp = resp
        self.calls = []

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        self.calls.append((url, headers))
        return self.resp


def _plat(resp) -> tuple[CamSodaPlatform, _Session]:
    session = _Session(resp)
    return CamSodaPlatform(session, {}), session


def test_camsoda_conserva_query_al_anadir_token():
    p, _ = _plat(_Resp(200, {
        "status": "public", "stream_name": "s", "token": "tok",
        "edge_servers": ["https://edge.example/live.m3u8?foo=1"],
    }))
    url = asyncio.run(p.get_stream_url("Modelo"))
    assert url == "https://edge.example/live.m3u8?foo=1&token=tok"


def test_camsoda_no_duplica_token_existente():
    p, _ = _plat(_Resp(200, {
        "status": "public", "stream_name": "s", "token": "nuevo",
        "edge_servers": ["https://edge.example/live.m3u8?token=viejo&foo=1"],
    }))
    url = asyncio.run(p.get_stream_url("Modelo"))
    assert url == "https://edge.example/live.m3u8?token=viejo&foo=1"


def test_camsoda_codifica_el_usuario_en_api_y_url():
    p, session = _plat(_Resp(404))
    assert asyncio.run(p.get_stream_url("Ana María")) is None
    url, headers = session.calls[0]
    assert url == "https://www.camsoda.com/api/v1/video/rtmp/Ana%20Mar%C3%ADa"
    assert headers["Referer"] == "https://www.camsoda.com/Ana%20Mar%C3%ADa"


def test_camsoda_espacia_peticiones_con_prioridad(monkeypatch):
    waits = []

    async def fake_wait(cls, host, min_interval, priority=0):
        waits.append((host, min_interval, priority))

    monkeypatch.setattr(camsoda._HostThrottle, "wait", classmethod(fake_wait))
    p, _ = _plat(_Resp(200, {
        "status": "public", "stream_name": "s", "token": "t",
        "edge_servers": ["https://edge.example"],
    }))
    assert asyncio.run(p.get_stream_url("Modelo")).endswith(
        "/Modelo/tracks-v1a1/mono.m3u8?token=t")
    assert waits == [("www.camsoda.com", 0.4, 10)]


def test_camsoda_429_activa_enfriamiento_compartido(monkeypatch):
    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(camsoda._HostThrottle, "wait", classmethod(no_wait))
    p, session = _plat(_Resp(429, headers={"Retry-After": "20"}))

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
        camsoda._HostThrottle._state.clear()

    asyncio.run(run())


def test_camsoda_403_marca_no_grabable_y_5xx_es_pasajero(monkeypatch):
    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(camsoda._HostThrottle, "wait", classmethod(no_wait))
    p, _ = _plat(_Resp(403))
    p.viewer_counts["modelo"] = 12
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert "Cloudflare" in p.unrecordable["modelo"]
    assert "modelo" not in p.viewer_counts

    p2, _ = _plat(_Resp(503))
    p2.unrecordable["modelo"] = "motivo previo"
    try:
        asyncio.run(p2.get_stream_url("Modelo"))
    except TransientPlatformError:
        pass
    else:
        raise AssertionError("5xx debe ser un fallo pasajero")
    assert p2.unrecordable["modelo"] == "motivo previo"


def test_camsoda_estado_limpia_espectadores_y_explica_privado():
    p, _ = _plat(_Resp(200, {
        "status": "offline", "viewers": 50,
    }))
    p.unrecordable["modelo"] = "viejo"
    p.viewer_counts["modelo"] = 50
    assert asyncio.run(p.get_stream_url("Modelo")) is None
    assert "modelo" not in p.viewer_counts
    assert "modelo" not in p.unrecordable

    p2, _ = _plat(_Resp(200, {"status": "private"}))
    p2.viewer_counts["modelo"] = 10
    assert asyncio.run(p2.get_stream_url("Modelo")) is None
    assert "modelo" not in p2.viewer_counts
    assert "privado" in p2.unrecordable["modelo"]
