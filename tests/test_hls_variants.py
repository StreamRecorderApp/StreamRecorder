from platforms.base import BasePlatform

MASTER = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Audio",DEFAULT=YES,URI="audio.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,AUDIO="aud"
360/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,AUDIO="aud"
720/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,AUDIO="aud"
720-b/index.m3u8
"""


def _platform() -> BasePlatform:
    # _parse_stream_variants no usa estado de la instancia: no hace falta sesión ni ajustes
    class _Fake(BasePlatform):
        def __init__(self) -> None:
            pass

        async def get_stream_url(self, username: str) -> str | None:
            return None

    return _Fake()


def test_master_404_se_marca_como_master_not_found(tmp_path):
    import asyncio
    from platforms.base import BasePlatform

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self.settings = {"grace_period_seconds": 0.1, "segment_poll_seconds": 0.01}
            self.media_urls = {}
            self.media_variants = {}
            self.media_secrets = {}
            self.record_outcomes = {}
            self.last_resolve_ok = True
            self.last_master_variants = []

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            return 404, "text/plain", b""

    plat = Plat()
    session = tmp_path / "Modelo-Stripchat-2026-12-29T00_14_59+01_00"
    asyncio.run(plat.record_stream("https://edge.example/master.m3u8", session))

    assert plat.record_outcomes[session.name] == "master_not_found"
    assert plat.media_variants == {}


def test_master_404_no_escribe_error_ruidoso(tmp_path, capsys):
    import asyncio
    from platforms.base import BasePlatform

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self.settings = {"grace_period_seconds": 0.1, "segment_poll_seconds": 0.01}
            self.media_urls = {}
            self.media_variants = {}
            self.media_secrets = {}
            self.record_outcomes = {}
            self.last_resolve_ok = True
            self.last_master_variants = []

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            return 404, "text/plain", b""

    plat = Plat()
    session = tmp_path / "Modelo-Stripchat-2026-12-31T18_54_00+01_00"
    asyncio.run(plat.record_stream("https://edge.example/master.m3u8", session))
    out = capsys.readouterr().out
    assert plat.record_outcomes[session.name] == "master_not_found"
    assert "Error HTTP 404 al solicitar master playlist" not in out
    assert "[!]" not in out


def test_master_403_sigue_siendo_link_expired(tmp_path):
    import asyncio
    from platforms.base import BasePlatform

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self.settings = {"grace_period_seconds": 0.1, "segment_poll_seconds": 0.01}
            self.media_urls = {}
            self.media_variants = {}
            self.media_secrets = {}
            self.record_outcomes = {}
            self.last_resolve_ok = True
            self.last_master_variants = []

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            return 403, "text/plain", b""

    plat = Plat()
    session = tmp_path / "Modelo-Chaturbate-2026-12-29T00_14_59+01_00"
    asyncio.run(plat.record_stream("https://edge.example/master.m3u8", session))

    assert plat.record_outcomes[session.name] == "link_expired"


def test_variants_sorted_and_resolved():
    variants, audio = _platform()._parse_stream_variants("https://cdn.example/master.m3u8", MASTER)
    assert [v["height"] for v in variants] == [720, 720, 360]
    assert variants[0]["url"] == "https://cdn.example/720/index.m3u8"
    assert variants[0]["bandwidth"] == 2500000
    assert audio["aud"] == [(True, "https://cdn.example/audio.m3u8")]


def test_media_playlist_has_no_variants():
    variants, audio = _platform()._parse_stream_variants(
        "https://cdn.example/live.m3u8",
        "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg1.ts\n",
    )
    assert variants == []
    assert audio == {}


def test_la_resolucion_manda_sobre_el_bitrate():
    # Caso del issue #3: una variante de menos resolución anuncia más bitrate que la de 960p
    master = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x480
480/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=1280x960
960/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=300000,RESOLUTION=640x360
360/index.m3u8
"""
    variants, _ = _platform()._parse_stream_variants("https://cdn.example/master.m3u8", master)
    assert [v["height"] for v in variants] == [960, 480, 360]
    assert variants[0]["url"] == "https://cdn.example/960/index.m3u8"


def test_variantes_verticales_eligen_la_mayor_altura():
    master = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=480x640
low/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=720x960
high/index.m3u8
"""
    plat = _platform()
    variants, _ = plat._parse_stream_variants("https://cdn.example/master.m3u8", master)
    assert [v["url"].rsplit("/", 2)[1] for v in variants] == ["high", "low"]
    assert plat._variant_is_better(variants[0], variants[1], "best")
    assert not plat._variant_is_better(variants[1], variants[0], "best")


def test_sin_resolucion_ordena_por_bitrate():
    master = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=500000
a/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1500000
b/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1000000,RESOLUTION=640x360
c/index.m3u8
"""
    variants, _ = _platform()._parse_stream_variants("https://cdn.example/master.m3u8", master)
    # la que trae resolución va primero; las que no, por bitrate
    assert [v["url"].rsplit("/", 2)[1] for v in variants] == ["c", "b", "a"]


def test_orden_segun_la_calidad_pedida():
    variants = [
        {"url": "960", "bandwidth": 600000, "width": 1280, "height": 960},
        {"url": "720", "bandwidth": 900000, "width": 1280, "height": 720},
        {"url": "480", "bandwidth": 1200000, "width": 640, "height": 480},
    ]
    order = BasePlatform._quality_order
    assert [v["url"] for v in order(variants, "best")] == ["960", "720", "480"]
    assert [v["url"] for v in order(variants, "bitrate")] == ["480", "720", "960"]
    assert [v["url"] for v in order(variants, "720p")] == ["720", "480"]
    assert [v["url"] for v in order(variants, "1080p")] == ["960", "720", "480"]
    # todas superan el tope: se queda la más pequeña primero
    assert [v["url"] for v in order(variants, "240p")] == ["480", "720", "960"]
    assert order([], "best") == []


class _Resp:
    def __init__(self, status: int, text: str = "") -> None:
        self.status = status
        self._text = text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def text(self) -> str:
        return self._text


class _Session:
    def __init__(self, status: int) -> None:
        self.status = status
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        return _Resp(self.status)


def test_lista_que_no_responde_se_abandona_pronto(tmp_path):
    import asyncio

    class _Fake(BasePlatform):
        def __init__(self) -> None:
            self.session = _Session(403)
            self.headers = {}
            self.calls = 0

        async def _media_fetch(self, url: str, headers=None, timeout=20):
            self.calls += 1
            return 403, "text/plain", b""

        async def get_stream_url(self, username: str) -> str | None:
            return None

    plat = _Fake()
    got = asyncio.run(plat._poll_playlist("https://cdn.example/x.m3u8", tmp_path,
                                         grace_period=40, poll_interval=0.01))
    assert got == 0
    assert plat.calls == 2  # un 403 de enlace caducado se corta aún antes


def _mouflon_token(token: str, secret: str) -> str:
    import base64
    import hashlib
    key = hashlib.sha256(secret.encode("utf-8")).digest()
    raw = bytes(b ^ key[i % len(key)] for i, b in enumerate(token.encode("utf-8")))
    return base64.b64encode(raw).decode("ascii")[::-1]


def test_mouflon_conserva_query_y_fragmento():
    secret = "secreto"
    obf = _mouflon_token("tokenplano", secret)
    url = f"https://cdn.example/seg_{obf}_123_part2.mp4?token=abc&exp=9#frag"
    out = BasePlatform._decrypt_mouflon_v2_url(url, secret)
    assert out == "https://cdn.example/seg_tokenplano_123_part2.mp4?token=abc&exp=9#frag"
    assert BasePlatform._decrypt_mouflon_v2_url(
        "https://cdn.example/no-coincide.mp4?token=abc", secret) == (
        "https://cdn.example/no-coincide.mp4?token=abc")


def test_live_rewrite_mouflon_conserva_token_en_segmento():
    plat = _platform()
    secret = "secreto"
    plat._mouflon_secret = secret
    obf = _mouflon_token("real", secret)
    text = ("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2.0,\n"
            f"#EXT-X-MOUFLON:URI:https://cdn.example/seg_{obf}_7.mp4?tok=zz\n"
            "media.mp4\n")
    out = plat.live_rewrite(text, "https://cdn.example/live.m3u8")
    assert out is not None
    assert "https://cdn.example/seg_real_7.mp4?tok=zz" in out


def test_record_stream_usa_el_audio_de_la_variante_que_funciona(tmp_path):
    import asyncio
    import platforms.base as base_module
    from platforms.base import BasePlatform

    calls = []

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self.settings = {"grace_period_seconds": 0.1, "segment_poll_seconds": 0.01}
            self.media_urls = {}
            self.media_variants = {}
            self.media_secrets = {}
            self.record_outcomes = {}
            self.last_resolve_ok = True
            self.last_master_variants = []

        async def get_stream_url(self, username):
            return None

        async def _resolve_playlists(self, stream_url, **kwargs):
            variants = [
                {"url": "https://cdn/bad", "audio_url": "https://cdn/audio-bad",
                 "width": 1280, "height": 720, "bandwidth": 1},
                {"url": "https://cdn/good", "audio_url": "https://cdn/audio-good",
                 "width": 640, "height": 360, "bandwidth": 1},
            ]
            return base_module.PlaylistResolution(
                "https://cdn/bad", "https://cdn/audio-bad", variants, True)

        async def _poll_playlist(self, playlist_url, target_dir, **kwargs):
            calls.append(playlist_url)
            target_dir.mkdir(parents=True, exist_ok=True)
            if playlist_url == "https://cdn/audio-bad":
                (target_dir / "bad.mp4").write_bytes(b"bad")
                await asyncio.sleep(5)
                return 1
            if playlist_url == "https://cdn/bad":
                await asyncio.sleep(0.02)
                return 0
            if playlist_url == "https://cdn/good":
                (target_dir / "good.mp4").write_bytes(b"g")
                return 2
            if playlist_url == "https://cdn/audio-good":
                (target_dir / "agood.mp4").write_bytes(b"a")
                return 2
            return 0

    plat = Plat()
    session = tmp_path / "Modelo-Chaturbate-2026-12-28T21_00_00+01_00"
    asyncio.run(plat.record_stream("https://stream.example", session))
    assert (session / "video" / "good.mp4").exists()
    assert (session / "audio" / "agood.mp4").exists()
    assert not (session / "audio" / "bad.mp4").exists()
    assert plat.media_urls[session.name] == ("https://cdn/good", "https://cdn/audio-good")


def test_record_stream_corta_si_falla_el_audio_y_conserva_video(tmp_path):
    import asyncio
    import time
    import platforms.base as base_module
    from platforms.base import BasePlatform

    started_audio = asyncio.Event()

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self.settings = {"grace_period_seconds": 1.0, "segment_poll_seconds": 0.01}
            self.media_urls = {}
            self.media_variants = {}
            self.media_secrets = {}
            self.record_outcomes = {}
            self.last_resolve_ok = True
            self.last_master_variants = []

        async def get_stream_url(self, username):
            return None

        async def _resolve_playlists(self, stream_url, **kwargs):
            v = {"url": "https://cdn/v", "audio_url": "https://cdn/a",
                 "width": 640, "height": 360, "bandwidth": 1}
            return base_module.PlaylistResolution("https://cdn/v", "https://cdn/a", [v], True)

        async def _poll_playlist(self, playlist_url, target_dir, **kwargs):
            target_dir.mkdir(parents=True, exist_ok=True)
            if playlist_url == "https://cdn/a":
                started_audio.set()
                return 0
            (target_dir / "v.mp4").write_bytes(b"v")
            await asyncio.sleep(5)  # el vídeo seguiría; debe cortarse al fallar el audio
            return 1

    async def run():
        plat = Plat()
        session = tmp_path / "Modelo-Chaturbate-2026-12-28T21_00_00+01_00"
        t0 = time.monotonic()
        await plat.record_stream("https://stream.example", session)
        return time.monotonic() - t0, session, plat

    elapsed, session, plat = asyncio.run(run())
    assert elapsed < 0.6
    assert (session / "video" / "v.mp4").exists()
    assert plat.media_urls[session.name] == ("https://cdn/v", None)
