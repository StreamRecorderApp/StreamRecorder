import asyncio
from pathlib import Path

from platforms.base import BasePlatform, PlaylistResolution


def _variants(*specs):
    out = []
    for height, width, bw, name in specs:
        out.append({
            "url": f"https://cdn.example/{name}.m3u8",
            "width": width,
            "height": height,
            "bandwidth": bw,
            "audio_group": None,
            "audio_url": None,
        })
    return out


class _RefreshPlat(BasePlatform):
    refresh_master_variants = True
    master_refresh_first_delay = 0.02
    master_refresh_fast_interval = 0.02
    master_refresh_slow_interval = 0.2
    master_upgrade_window = 2.0

    def __init__(self):
        super().__init__(None, {"grace_period_seconds": 0.2, "segment_poll_seconds": 0.01})
        self.initial = _variants((640, 480, 800000, "640"), (240, 320, 200000, "240"))
        self.better = _variants((960, 720, 900000, "960"), (640, 480, 800000, "640"),
                                (240, 320, 200000, "240"))
        self.calls = []
        self.polled = []

    async def get_stream_url(self, username):
        return None

    async def _resolve_playlists(self, master_url, text=None, out_variants=None, out_result=None):
        self.calls.append(master_url)
        variants = self.better if len(self.calls) > 1 else self.initial
        return PlaylistResolution(variants[0]["url"], None, list(variants), True)

    async def _poll_playlist(self, playlist_url, target_dir, **kwargs):
        self.polled.append(playlist_url)
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "000000_init.mp4").write_bytes(b"init")
        (target_dir / "000001.mp4").write_bytes(b"seg")
        if playlist_url.endswith("/960.m3u8"):
            return 1
        await asyncio.Event().wait()  # la variante inicial sigue viva hasta el upgrade


def test_master_refresh_reinicia_con_la_calidad_superior(tmp_path):
    async def scenario():
        plat = _RefreshPlat()
        master = "https://edge.example/master.m3u8"
        first = tmp_path / "Modelo-Stripchat-1"
        await plat.record_stream(master, first)
        assert plat.record_outcomes[first.name] == "variant_upgraded"
        assert master in plat.master_upgrade_hints

        second = tmp_path / "Modelo-Stripchat-2"
        await plat.record_stream(master, second)
        assert plat.polled == [
            "https://cdn.example/640.m3u8",
            "https://cdn.example/960.m3u8",
        ]
        assert second.name not in plat.record_outcomes
        # El hint evita volver a pedir el master en el arranque de la nueva sesión.
        assert plat.calls.count(master) == 2  # una inicial de la 1.ª sesión + un refresco

    asyncio.run(scenario())


class _LateBetterPlat(BasePlatform):
    refresh_master_variants = True
    master_refresh_first_delay = 0.01
    master_refresh_fast_interval = 0.01
    master_refresh_slow_interval = 0.01
    master_upgrade_window = 0.0

    def __init__(self):
        super().__init__(None, {"grace_period_seconds": 0.2, "segment_poll_seconds": 0.01})
        # Vertical (width x height): 480x640 reducida -> 720x960
        self.initial = _variants((640, 480, 700000, "480"), (480, 360, 300000, "360"))
        self.better = _variants((960, 720, 1100000, "960"), (640, 480, 700000, "480"),
                                (480, 360, 300000, "360"))
        self.calls = []
        self.polled = []
        self.refreshed = asyncio.Event()

    async def get_stream_url(self, username):
        return None

    async def _resolve_playlists(self, master_url, text=None, out_variants=None, out_result=None):
        self.calls.append(master_url)
        if len(self.calls) == 1:
            return PlaylistResolution(self.initial[0]["url"], None, list(self.initial), True)
        self.refreshed.set()
        return PlaylistResolution(self.better[0]["url"], None, list(self.better), True)

    async def _poll_playlist(self, playlist_url, target_dir, **kwargs):
        self.polled.append(playlist_url)
        target_dir.mkdir(parents=True, exist_ok=True)
        if playlist_url.endswith("/960.m3u8"):
            (target_dir / "000000_init.mp4").write_bytes(b"init")
            (target_dir / "000001.mp4").write_bytes(b"seg")
            return 1
        await self.refreshed.wait()
        return 0


def test_refresco_fuera_de_ventana_sube_a_variante_vertical_mejor(tmp_path):
    async def scenario():
        plat = _LateBetterPlat()
        master = "https://edge.example/hls/123/master/123_auto.m3u8"
        session = tmp_path / "Modelo-Stripchat-1"
        await asyncio.wait_for(plat.record_stream(master, session), timeout=2.0)
        assert plat.record_outcomes[session.name] == "variant_upgraded"
        assert master in plat.master_upgrade_hints
        hint = plat.master_upgrade_hints[master][1]
        assert hint.video_url == "https://cdn.example/960.m3u8"
        assert (hint.variants[0]["width"], hint.variants[0]["height"]) == (720, 960)
        assert set(plat.calls) == {master}
        assert len(plat.calls) >= 2

    asyncio.run(scenario())


class _BelowMaxPlat(BasePlatform):
    refresh_master_variants = False

    def __init__(self, active_url: str):
        super().__init__(None, {"grace_period_seconds": 0.2, "segment_poll_seconds": 0.01})
        self.variants = _variants(
            (960, 720, 1100000, "960"),
            (640, 480, 700000, "480"),
        )
        self.active_url = active_url

    async def get_stream_url(self, username):
        return None

    async def _resolve_playlists(self, stream_url, text=None, out_variants=None, out_result=None):
        return PlaylistResolution(self.active_url, None, list(self.variants), True)

    async def _poll_playlist(self, playlist_url, target_dir, **kwargs):
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "000000_init.mp4").write_bytes(b"init")
        (target_dir / "000001.mp4").write_bytes(b"seg")
        return 1


def test_log_cuando_graba_por_debajo_de_la_maxima_del_master(tmp_path, capsys):
    plat = _BelowMaxPlat("https://cdn.example/480.m3u8")
    session = tmp_path / "Modelo-Stripchat-1"
    asyncio.run(plat.record_stream("https://edge.example/master.m3u8", session))
    out = capsys.readouterr().out
    assert "[i]" in out
    assert "master solo lista 960p; grabando 640p; se reintentara el refresco" in out


def test_sin_log_cuando_ya_graba_la_maxima_del_master(tmp_path, capsys):
    plat = _BelowMaxPlat("https://cdn.example/960.m3u8")
    session = tmp_path / "Modelo-Stripchat-1"
    asyncio.run(plat.record_stream("https://edge.example/master.m3u8", session))
    out = capsys.readouterr().out
    assert "master solo lista" not in out
    assert "se reintentara el refresco" not in out
    assert "calidad elegida 720x960" in out
