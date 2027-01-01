"""CORS del motor: el visor pide listas y segmentos desde otro origen (WebView de Tauri).

Las respuestas en streaming (segmentos del directo y eventos SSE) preparan sus cabeceras dentro
del handler, así que las tienen que traer puestas: el middleware ya no puede añadirlas.
"""
from __future__ import annotations

import asyncio

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request

import api

ORIGIN = "http://tauri.localhost"


async def _segment(request: web.Request) -> web.StreamResponse:
    resp = web.StreamResponse(headers={
        "Content-Type": "video/mp4",
        "Cache-Control": "no-store",
        **api._cors_headers(request),
    })
    await resp.prepare(request)
    await resp.write(b"datos")
    await resp.write_eof()
    return resp


async def _plain(request: web.Request) -> web.Response:
    return web.json_response({"ok": True})


def _app() -> web.Application:
    app = web.Application(middlewares=[api.origin_guard])
    app.router.add_get("/api/live/seg/tok/s.mp4", _segment)
    app.router.add_get("/api/plain", _plain)
    return app


async def _get(path: str, origin: str | None) -> tuple[int, dict, bytes]:
    async with TestClient(TestServer(_app())) as client:
        headers = {"Origin": origin} if origin else {}
        async with client.get(path, headers=headers) as resp:
            return resp.status, dict(resp.headers), await resp.read()


def test_cors_headers_for_allowed_origin():
    ok = api._cors_headers(make_mocked_request("GET", "/api/x", headers={"Origin": ORIGIN}))
    assert ok["Access-Control-Allow-Origin"] == ORIGIN
    assert ok["Vary"] == "Origin"
    foreign = api._cors_headers(
        make_mocked_request("GET", "/api/x", headers={"Origin": "https://ejemplo.com"})
    )
    assert foreign == {}


def test_streaming_segment_carries_cors_headers():
    status, headers, body = asyncio.run(_get("/api/live/seg/tok/s.mp4", ORIGIN))
    assert status == 200
    assert body == b"datos"
    assert headers.get("Access-Control-Allow-Origin") == ORIGIN


def test_buffered_response_carries_cors_headers():
    status, headers, _ = asyncio.run(_get("/api/plain", ORIGIN))
    assert status == 200
    assert headers.get("Access-Control-Allow-Origin") == ORIGIN


def test_foreign_origin_is_rejected():
    status, headers, _ = asyncio.run(_get("/api/plain", "https://ejemplo.com"))
    assert status == 403
    assert "Access-Control-Allow-Origin" not in headers


def test_no_origin_no_cors():
    status, headers, _ = asyncio.run(_get("/api/live/seg/tok/s.mp4", None))
    assert status == 200
    assert "Access-Control-Allow-Origin" not in headers

def test_las_miniaturas_no_bloquean_el_estado(tmp_path, monkeypatch):
    import asyncio
    import web_panel as wp

    calls = []

    async def fake_ensure(*args, **kwargs):
        calls.append(args)
        return None

    monkeypatch.setattr(wp, "_ensure_session_thumb", fake_ensure)
    monkeypatch.setattr(wp, "_THUMB_ATTEMPTS", {})
    monkeypatch.setattr(wp, "_THUMB_TASKS", {})
    name = "Modelo-Chaturbate-2026-12-14T12_00_00+01_00"

    async def run():
        wp.schedule_session_thumb(tmp_path, name, "ffmpeg")
        wp.schedule_session_thumb(tmp_path, name, "ffmpeg")  # no se duplica
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert len(calls) == 1
    assert wp.session_thumb_path(tmp_path, name) is None


def test_feed_easy_arranca_cerca_del_final_y_salta_huecos(tmp_path):
    import asyncio
    import api

    class FakeStdin:
        def __init__(self):
            self.writes = []

        def write(self, data):
            self.writes.append(bytes(data))

        async def drain(self):
            return None

        def close(self):
            return None

    class FakeProc:
        def __init__(self):
            self.returncode = None
            self.stdin = FakeStdin()

        async def wait(self):
            return 0

    video = tmp_path / "video"
    video.mkdir()
    (video / "000000_init.mp4").write_bytes(b"INIT")
    for i in range(1, 101):
        (video / f"{i:06d}.m4s").write_bytes(f"|F{i}|".encode())

    async def run_tail():
        proc = FakeProc()
        task = asyncio.create_task(api._feed_easy(proc, video))
        for _ in range(300):
            if b"|F100|" in b"".join(proc.stdin.writes):
                break
            await asyncio.sleep(0.01)
        proc.returncode = 0
        await asyncio.wait_for(task, timeout=2.0)
        joined = b"".join(proc.stdin.writes).decode()
        return [joined.count(f"|F{i}|") for i in range(1, 101)]

    seen = asyncio.run(run_tail())
    assert seen[0] == 0  # no empieza por el fragmento 1
    assert seen[-1] == 1  # sí llega al último
    assert sum(seen) <= 35  # solo la cola reciente

    # Hueco en la numeración: 1,2,4,5 -> debe saltar de 2 a 4 sin quedarse colgado.
    gap_dir = tmp_path / "gap"
    gap_dir.mkdir()
    (gap_dir / "000000_init.mp4").write_bytes(b"INIT")
    for i in (1, 2, 4, 5):
        (gap_dir / f"{i:06d}.m4s").write_bytes(f"|G{i}|".encode())

    async def run_gap():
        proc = FakeProc()
        task = asyncio.create_task(api._feed_easy(proc, gap_dir))
        for _ in range(100):
            if len(proc.stdin.writes) >= 6:
                break
            await asyncio.sleep(0.01)
        proc.returncode = 0
        await asyncio.wait_for(task, timeout=2.0)
        return b"".join(proc.stdin.writes).decode()

    data = asyncio.run(run_gap())
    for tag in ("|G1|", "|G2|", "|G4|", "|G5|"):
        assert tag in data


def test_proxy_solo_vive_para_su_sesion_actual():
    import api
    live_urls = {"chaturbate::modelo": ("url", {}, object())}
    dirs = {"chaturbate::modelo": "C:/tmp/Modelo-Chaturbate-2026-12-28T21_00_00+01_00"}
    old = {"key": "chaturbate::modelo", "session": "Modelo-Chaturbate-2026-12-28T21_00_00+01_00"}
    new = {"key": "chaturbate::modelo", "session": "Modelo-Chaturbate-2026-12-28T21_10_00+01_00"}
    assert api._proxy_matches_session(old, live_urls, dirs) is True
    assert api._proxy_matches_session(new, live_urls, dirs) is False
    assert api._proxy_matches_session(old, {}, dirs) is False
    dirs.clear()
    assert api._proxy_matches_session(old, live_urls, dirs) is False


def test_stop_remux_espera_al_proceso_y_borra_directorio(tmp_path):
    import asyncio
    import api

    waited = asyncio.Event()
    terminated = {"done": False}

    class FakeProc:
        returncode = None

        def terminate(self):
            terminated["done"] = True

        async def wait(self):
            waited.set()
            return 0

    class FakeStdin:
        def close(self):
            pass

    class FakeFeed:
        def __init__(self):
            self.cancelled = False

        def done(self):
            return False

        def cancel(self):
            self.cancelled = True

        def __await__(self):
            async def _wait():
                raise asyncio.CancelledError
            return _wait().__await__()

    out = tmp_path / "remux"
    out.mkdir()
    (out / "index.m3u8").write_text("x")
    feed = FakeFeed()
    r = {"proc": FakeProc(), "feed": feed, "dir": out, "log": None}

    async def run():
        await asyncio.wait_for(api._stop_remux_entry(r), timeout=2.0)

    asyncio.run(run())
    assert terminated["done"] is True
    assert feed.cancelled is True
    assert not out.exists()
