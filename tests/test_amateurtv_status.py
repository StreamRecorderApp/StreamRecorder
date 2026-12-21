"""Estado de AmateurTV: en privado, errores HTTP y listas que no se pueden leer."""
import asyncio

from platforms.amateurtv import AmateurTVPlatform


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
