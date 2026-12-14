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
