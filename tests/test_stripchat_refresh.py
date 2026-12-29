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
