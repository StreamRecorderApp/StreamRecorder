"""URL del master playlist de Stripchat: usar los datos del modelo, no los de otra tarjeta."""
import asyncio
import json

import pytest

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


def test_stripchat_bloque_sin_campos_no_rescata_datos_de_tarjeta(monkeypatch):
    html = (
        '{"cards":[{"streamName":"11111111","hlsStreamHost":"other.example",'
        '"status":"public","isLive":true}],'
        '"viewCamBase":{"model":{"isLive":true}}}'
    )
    plat = _platform(monkeypatch, html)
    assert asyncio.run(plat.get_stream_url("bambi_lu")) is None


def test_stripchat_bloque_sin_status_no_hereda_privado_de_tarjeta(monkeypatch):
    html = (
        '{"cards":[{"status":"private","isLive":true}],'
        '"viewCamBase":{"model":{"isLive":true,"streamName":"22222222"}}}'
    )
    plat = _platform(monkeypatch, html)
    assert asyncio.run(plat.get_stream_url("bambi_lu")) is None
    assert plat.unrecordable == {}


def test_stripchat_bloque_truncado_no_rescata_datos_de_tarjeta(monkeypatch):
    html = (
        '{"cards":[{"streamName":"11111111","hlsStreamHost":"other.example",'
        '"status":"public","isLive":true}],'
        '"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"description":"' + ("x" * 25000) + '","streamName":"22222222"}}}'
    )
    plat = _platform(monkeypatch, html)
    assert asyncio.run(plat.get_stream_url("bambi_lu")) is None


def test_stripchat_bloque_sin_hls_host_usa_el_host_por_defecto(monkeypatch):
    html = (
        '{"cards":[{"hlsStreamHost":"other.example"}],'
        '"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"99999999"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.doppiocdn.media/hls/99999999/master/99999999_auto.m3u8"


def test_stripchat_hls_host_con_barras_escapadas_se_desescapa(monkeypatch):
    html = (
        '{"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"55555555",'
        '"hlsStreamHost":"https:\\/\\/hls.doppiocdn.media"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.hls.doppiocdn.media/hls/55555555/master/55555555_auto.m3u8"


def test_stripchat_streamname_url_con_barras_escapadas_se_desescapa(monkeypatch):
    html = (
        '{"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"https:\\/\\/edge-hls.doppiocdn.media\\/hls\\/55555555'
        '\\/master\\/55555555_auto.m3u8"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.doppiocdn.media/hls/55555555/master/55555555_auto.m3u8"


@pytest.mark.parametrize("raw_host", [
    "evil.com@attacker.example",
    "hls.other-host.tv",
    "https://evil.com@attacker.example",
    "edge-hls.doppiocdn.media.evil.com",
    "edge-hls.doppiocdn.media:443",
    "hls.doppiocdn.media/x",
    "hls.doppiocdn.media evil",
])
def test_stripchat_hls_host_ajeno_o_con_arroba_cae_al_host_por_defecto(monkeypatch, raw_host):
    html = (
        '{"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"77777777","hlsStreamHost":' + json.dumps(raw_host) + "}}}"
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.doppiocdn.media/hls/77777777/master/77777777_auto.m3u8"
    assert "attacker.example" not in url
    assert "other-host.tv" not in url


def test_stripchat_pagina_sin_bloque_de_modelo_usa_el_html_completo(monkeypatch):
    html = (
        '{"status":"public","isLive":true,"streamName":"12345678",'
        '"hlsStreamHost":"doppiocdn.media"}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.doppiocdn.media/hls/12345678/master/12345678_auto.m3u8"


def test_stripchat_ignora_streamurl_que_no_es_lista_hls(monkeypatch):
    html = (
        '{"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"88888888","hlsStreamHost":"doppiocdn.media",'
        '"streamUrl":"https://cdn.example/preview.mp4"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.doppiocdn.media/hls/88888888/master/88888888_auto.m3u8"


def test_stripchat_usa_viewcambase_si_viewcam_va_primero_sin_streamname(monkeypatch):
    # Forma real de la pagina: "viewCam" (visor, sin streamName) y despues
    # "viewCamBase.model" (modelo, con streamName). El host esta fuera de ambos.
    viewer = (
        '{"playerStatus":"public","modelUsername":"Lust_One_",'
        '"userStreamName":"","pad":"' + ("x" * 11000) + '"}'
    )
    model = (
        '{"id":180412567,"status":"public","isLive":true,'
        '"username":"Lust_One_","streamName":"180412567"}'
    )
    html = (
        '<script>window.__DATA__={"cards":[{"streamName":"99999999",'
        '"status":"private","isLive":false,"hlsStreamHost":"other.example"}],'
        '"hlsStreamHost":"doppiocdn.media",'
        '"viewCam":{"model":' + viewer + '},'
        '"viewCamBase":{"model":' + model + '}}</script>'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Lust_One_"))
    assert url == "https://edge-hls.doppiocdn.media/hls/180412567/master/180412567_auto.m3u8"
    assert plat.unrecordable == {}


def test_stripchat_bloque_viewcam_truncado_pasa_al_viewcambase(monkeypatch):
    html = (
        '{"viewCam":{"model":{"playerStatus":"public",'
        '"pad":"' + ("x" * 25000) + '"}},'
        '"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"180412567"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Lust_One_"))
    assert url == "https://edge-hls.doppiocdn.media/hls/180412567/master/180412567_auto.m3u8"


def test_stripchat_prefiere_viewcambase_sobre_viewcam_si_ambos_tienen_modelo(monkeypatch):
    html = (
        '{"viewCam":{"model":{"status":"public","isLive":true,'
        '"streamName":"11111111"}},'
        '"viewCamBase":{"model":{"status":"public","isLive":true,'
        '"streamName":"22222222"}}}'
    )
    plat = _platform(monkeypatch, html)
    url = asyncio.run(plat.get_stream_url("Modelo"))
    assert url == "https://edge-hls.doppiocdn.media/hls/22222222/master/22222222_auto.m3u8"


def test_stripchat_viewcam_sin_streamname_y_viewcambase_null_no_marca_privado(monkeypatch):
    html = (
        '{"viewCam":{"model":{"playerStatus":"public","modelUsername":"Lust_One_",'
        '"userStreamName":"","status":"private","isLive":true}},'
        '"viewCamBase":{"model":null}}'
    )
    plat = _platform(monkeypatch, html)
    assert asyncio.run(plat.get_stream_url("Lust_One_")) is None
    assert plat.unrecordable == {}
