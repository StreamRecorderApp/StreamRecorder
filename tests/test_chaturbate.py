import asyncio
from urllib.parse import urlsplit
import zlib

import pytest

import platforms.base as base_module
from platforms.base import RateLimited
from platforms.chaturbate import ChaturbatePlatform


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)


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

def test_quality_override_is_temporary():
    from platforms.base import quality_override, recording_quality
    base = {"recording_quality": "best"}
    assert recording_quality(base) == "best"
    with quality_override("720p"):
        assert recording_quality(base) == "720p"
    assert recording_quality(base) == "best"


def test_nvenc_worker_applies_model_overrides(tmp_path):
    from core.nvenc_worker import NvencWorker
    config = {
        "settings": {"filename_template": "{model_username}-{platform}-{DateTime}",
                     "folder_per_model": True, "render_mode": "copy", "video_codec": "h264",
                     "watermark_text": ""},
        "paths": {"output_dir": str(tmp_path / "out"), "temp_dir": str(tmp_path / "tmp"),
                  "ffmpeg_path": "ffmpeg"},
    }
    worker = NvencWorker(config)
    worker.apply_settings(config, {
        "filename_template": "{Platform}_[{model_username}]", "folder_per_model": False,
        "render_mode": "nvenc", "video_codec": "hevc", "watermark_text": "Marca",
    })
    assert worker.filename_template == "{Platform}_[{model_username}]"
    assert worker.folder_per_model is False
    assert worker.render_mode == "nvenc"
    assert worker.codec == "hevc"
    assert worker.watermark_text == "Marca"


def test_chaturbate_guarda_los_espectadores():
    plat = _platform(200, {"room_status": "public", "hls_source": "https://edge.example/llhls.m3u8",
                           "num_viewers": 1234})
    assert asyncio.run(plat.get_stream_url("Ana")) == "https://edge.example/llhls.m3u8"
    assert plat.viewer_counts["ana"] == 1234
    # Si la sala deja de responder o no está pública, no se queda un número viejo
    plat_z = _platform(200, {"room_status": "offline", "num_viewers": 0})
    assert asyncio.run(plat_z.get_stream_url("Ana")) is None
    assert plat_z.viewer_counts["ana"] == 0
    plat_403 = _platform(403, {"detail": "banned"})
    assert asyncio.run(plat_403.get_stream_url("Ana")) is None
    assert "ana" not in plat_403.viewer_counts


def test_429_corta_rapido_y_comparte_enfriamiento():
    from platforms.base import RateLimited

    class _Resp429:
        status = 429
        headers = {"Retry-After": "5"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def json(self, content_type=None):
            return {}

    class _Session429:
        def __init__(self):
            self.calls = 0

        def get(self, *args, **kwargs):
            self.calls += 1
            return _Resp429()

    async def run():
        session = _Session429()
        plat = ChaturbatePlatform(session, {})
        plat.api_min_interval = 0
        try:
            await plat.get_stream_url("Ana")
        except RateLimited as first:
            assert first.retry_after == 5.0
        else:
            raise AssertionError("debe lanzar RateLimited")
        assert session.calls == 1
        # Durante el enfriamiento ni siquiera se llama a la sesión HTTP.
        try:
            await plat.get_stream_url("Ana")
        except RateLimited as second:
            assert 0 < second.retry_after <= 5.0
        else:
            raise AssertionError("debe respetar el enfriamiento")
        assert session.calls == 1

    asyncio.run(run())


def test_posts_y_perfiles_no_se_tragan_rate_limited(monkeypatch):
    from platforms.base import RateLimited
    from core import posts, profiles

    async def fake_api(*args, **kwargs):
        raise RateLimited("limitado", retry_after=30)

    plat = ChaturbatePlatform(_Session(200, {}), {})
    monkeypatch.setattr(plat, "_api_get_json", fake_api)
    try:
        asyncio.run(posts._fetch_chaturbate(plat, "Ana"))
    except RateLimited:
        pass
    else:
        raise AssertionError("posts debe propagar RateLimited")

    async def resolver(set_id):
        raise RateLimited("limitado", retry_after=30)

    class Conn:
        photo_video_links = staticmethod(resolver)

    try:
        asyncio.run(profiles._expand_media_sources(Conn(), [{"set_id": 1, "kind": "photo"}]))
    except RateLimited:
        pass
    else:
        raise AssertionError("perfiles debe propagar RateLimited")


def test_errores_transitorios_no_marcan_offline():
    from platforms.base import TransientPlatformError

    for status, data in ((500, None), (503, None), (403, None), (200, None)):
        plat = _platform(status, data)
        try:
            asyncio.run(plat.get_stream_url("Ana"))
        except TransientPlatformError:
            pass
        else:
            raise AssertionError(f"HTTP {status} sin datos debería ser transitorio")
        assert "ana" not in plat.unrecordable


def test_error_transitorio_conserva_ultimo_estado_conocido():
    from platforms.base import TransientPlatformError

    plat = _platform(200, {"room_status": "public", "hls_source": "https://edge.example/a.m3u8",
                           "num_viewers": 42})
    assert asyncio.run(plat.get_stream_url("Ana")) == "https://edge.example/a.m3u8"
    assert plat.viewer_counts["ana"] == 42
    plat.session = _Session(503, None)
    try:
        asyncio.run(plat.get_stream_url("Ana"))
    except TransientPlatformError:
        pass
    else:
        raise AssertionError("503 debe ser transitorio")
    assert plat.viewer_counts["ana"] == 42


def test_host_throttle_estado_es_weakkey_por_event_loop():
    import weakref
    from platforms.base import _HostThrottle

    assert isinstance(_HostThrottle._state, weakref.WeakKeyDictionary)

    async def set_cd():
        _HostThrottle.set_cooldown("weak-test-host", 30.0)
        return _HostThrottle.cooldown_remaining("weak-test-host")

    assert asyncio.run(set_cd()) > 0.0

    async def read_cd():
        return _HostThrottle.cooldown_remaining("weak-test-host")

    assert asyncio.run(read_cd()) == 0.0


def test_api_get_json_429_sale_de_la_respuesta_sin_dormir(monkeypatch):
    import platforms.base as base
    from platforms.base import RateLimited, _HostThrottle

    closed = []

    class Resp:
        status = 429
        headers = {"Retry-After": "7"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            closed.append(True)
            return False

        async def json(self, content_type=None):
            raise AssertionError("no debe leer JSON de un 429")

    class Session:
        def get(self, *args, **kwargs):
            return Resp()

    async def forbidden_sleep(_delay):
        raise AssertionError("no debe dormir con la respuesta abierta")

    async def run():
        plat = ChaturbatePlatform(Session(), {})
        plat.api_min_interval = 0
        monkeypatch.setattr(base.asyncio, "sleep", forbidden_sleep)
        try:
            await plat._api_get_json("https://chaturbate.com/api/x/", priority=10)
        except RateLimited as exc:
            assert exc.retry_after == 7.0
        else:
            raise AssertionError("429 debe lanzar RateLimited")
        _HostThrottle._state.clear()

    asyncio.run(run())
    assert closed == [True]


def test_429_espacia_las_siguientes_peticiones_y_se_relaja(monkeypatch):
    import platforms.base as base
    from platforms.base import RateLimited, _HostThrottle

    class Resp:
        def __init__(self, status):
            self.status = status
            self.headers = {"Retry-After": "5"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def json(self, content_type=None):
            return {"room_status": "offline"}

    class Session:
        def __init__(self):
            self.next_status = 429

        def get(self, *args, **kwargs):
            return Resp(self.next_status)

    waits = []

    async def fake_wait(cls, host, min_interval, priority=0):
        waits.append(round(float(min_interval), 4))

    monkeypatch.setattr(_HostThrottle, "wait", classmethod(fake_wait))

    async def run():
        session = Session()
        plat = ChaturbatePlatform(session, {})
        try:
            await plat._api_get_json("https://chaturbate.com/api/x/", priority=10)
        except RateLimited:
            pass
        else:
            raise AssertionError("429 debe lanzar RateLimited")
        _HostThrottle._state.clear()
        session.next_status = 200
        for _ in range(60):
            await plat._api_get_json("https://chaturbate.com/api/x/", priority=10)
        _HostThrottle._state.clear()

    asyncio.run(run())
    assert waits[0] == 2.5
    assert waits[1] == 3.75  # el primer 429 alarga el espaciado un 50 %
    assert 2.5 <= waits[-1] < waits[1]  # tras respuestas válidas se relaja


def test_sala_en_privado_explica_motivo_y_se_limpia():
    plat = _platform(200, {"room_status": "private"})
    assert asyncio.run(plat.get_stream_url("Ana")) is None
    assert "privado" in plat.unrecordable["ana"]

    plat.session = _Session(200, {"room_status": "offline"})
    assert asyncio.run(plat.get_stream_url("Ana")) is None
    assert "ana" not in plat.unrecordable

    plat.session = _Session(200, {"room_status": "public",
                                  "hls_source": "https://edge.example/llhls.m3u8"})
    assert asyncio.run(plat.get_stream_url("Ana")) == "https://edge.example/llhls.m3u8"
    assert "ana" not in plat.unrecordable
