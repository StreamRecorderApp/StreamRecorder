import asyncio
import zlib

import pytest

from platforms.base import RateLimited
from platforms.chaturbate import ChaturbatePlatform


class _Resp:
    def __init__(self, status: int, data):
        self.status = status
        self._data = data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self._data


class _Session:
    def __init__(self, status: int, data):
        self.status = status
        self.data = data

    def get(self, *args, **kwargs):
        return _Resp(self.status, self.data)


def _platform(status: int, data) -> ChaturbatePlatform:
    plat = ChaturbatePlatform(_Session(status, data), {})
    plat.api_min_interval = 0  # sin el espaciado real en el test
    return plat


def test_sala_baneada_explica_el_motivo():
    plat = _platform(403, {"status": 403, "detail": "This room has been banned."})
    assert asyncio.run(plat.get_stream_url("hidden_gem_")) is None
    assert plat.unrecordable["hidden_gem_"] == "This room has been banned."


def test_sala_publica_devuelve_el_enlace():
    plat = _platform(200, {"room_status": "public", "hls_source": "https://edge.example/llhls.m3u8"})
    assert asyncio.run(plat.get_stream_url("Ana")) == "https://edge.example/llhls.m3u8"
    assert "ana" not in plat.unrecordable


class _RespCorrupta(_Resp):
    async def json(self, content_type=None):
        raise zlib.error("Error -3 while decompressing data: incorrect header check")


class _SessionCorrupta(_Session):
    def get(self, *args, **kwargs):
        return _RespCorrupta(200, None)


def test_respuesta_corrupta_se_trata_como_bloqueo():
    plat = ChaturbatePlatform(_SessionCorrupta(200, None), {})
    plat.api_min_interval = 0
    with pytest.raises(RateLimited):
        asyncio.run(plat._api_get_json("https://chaturbate.com/api/chatvideocontext/x/"))

def test_photo_video_links_uses_the_public_api(monkeypatch):
    calls = []

    async def fake(self, url, headers=None, retries=3):
        calls.append((url, headers or {}))
        return 200, {"error": None, "urls": ["https://cdn.example/a.jpg", "http://insecure/x"]}

    monkeypatch.setattr(ChaturbatePlatform, "_api_get_json", fake)
    plat = ChaturbatePlatform.__new__(ChaturbatePlatform)
    plat.headers = {"User-Agent": "test"}
    assert asyncio.run(plat.photo_video_links(123)) == ["https://cdn.example/a.jpg"]
    assert "photo_videos/api/photoset_links/123/" in calls[0][0]
    assert calls[0][1].get("X-Requested-With") == "XMLHttpRequest"
    # Un id que no es un número no llega a pedir nada
    assert asyncio.run(plat.photo_video_links("no-es-un-id")) == []
    assert len(calls) == 1
