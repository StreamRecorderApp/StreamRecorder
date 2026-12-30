"""Caché de binarios de ffmpeg/ffprobe en /api/state."""
import asyncio
import threading

import api


def test_cancellation_during_resolution_keeps_cache_consistent():
    cache = {"key": "old", "value": ("old-ffmpeg", "old-ffprobe")}
    started = threading.Event()
    release = threading.Event()

    def resolver():
        started.set()
        release.wait(2)
        return ("new-ffmpeg", "new-ffprobe")

    async def scenario():
        task = asyncio.create_task(api._cached_bins(cache, "new", resolver))
        while not started.is_set():
            await asyncio.sleep(0.01)
        task.cancel()
        release.set()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return dict(cache)

    assert asyncio.run(scenario()) == {
        "key": "old",
        "value": ("old-ffmpeg", "old-ffprobe"),
    }


def test_normal_path_resolves_once_and_caches():
    calls = []

    def resolver():
        calls.append(1)
        return ("ffmpeg-bin", "ffprobe-bin")

    async def scenario():
        cache = {"key": None, "value": None}
        first = await api._cached_bins(cache, "key-a", resolver)
        second = await api._cached_bins(cache, "key-a", resolver)
        return cache, first, second

    cache, first, second = asyncio.run(scenario())
    assert first == second == ("ffmpeg-bin", "ffprobe-bin")
    assert len(calls) == 1
    assert cache == {"key": "key-a", "value": ("ffmpeg-bin", "ffprobe-bin")}
