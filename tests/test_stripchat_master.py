"""URL del master playlist de Stripchat: usar los datos del modelo, no los de otra tarjeta."""
import asyncio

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


def _platform(monkeypatch, text: str) -> StripchatPlatform:
    async def fake_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(stripchat_module._HostThrottle, "wait", classmethod(fake_wait))
    return StripchatPlatform(_Session(text), {})


def test_stripchat_usa_el_streamname_del_modelo_y_no_el_de_otra_tarjeta(monkeypatch):
    html = (
        '<script>window.__DATA__ = {"cards":[{"streamName":"11111111",'
        '"hlsStreamHost":"other.example"}],'
        '"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"22222222","hlsStreamHost":"doppiocdn.media"}}}</script>'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("bambi_lu"))
    assert url == "https://edge-hls.doppiocdn.media/hls/22222222/master/22222222_auto.m3u8"
    assert plat.unrecordable == {}


def test_stripchat_no_duplica_edge_hls_si_el_host_ya_lo_trae(monkeypatch):
    html = (
        '{"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"33333333","hlsStreamHost":"edge-hls.doppiocdn.media"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.doppiocdn.media/hls/33333333/master/33333333_auto.m3u8"


def test_stripchat_usa_la_lista_explicita_si_la_pagina_la_trae(monkeypatch):
    html = (
        '{"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"44444444","hlsStreamHost":"doppiocdn.media",'
        '"hlsPlaylist":"https://edge-hls.doppiocdn.media/hls/44444444/master/44444444_auto.m3u8?token=abc"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == (
        "https://edge-hls.doppiocdn.media/hls/44444444/master/44444444_auto.m3u8?token=abc"
    )
