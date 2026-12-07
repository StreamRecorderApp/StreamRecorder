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
