"""Acceso al panel: en local se abre solo; desde otra máquina hace falta el token."""
from __future__ import annotations

import asyncio

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request
import pytest

import api
import web_panel as wp
from core import auth
from core.config_manager import ConfigManager
from core.session_manager import SessionManager

TOKEN = "t" * 40


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setattr(auth, "_TOKEN", TOKEN)


def _request(path: str = "/", remote: str = "127.0.0.1", headers: dict | None = None):
    req = make_mocked_request("GET", path, headers=headers or {})
    req._transport_peername = (remote, 12345)
    return req


async def _panel(request: web.Request) -> web.Response:
    return web.Response(text="panel")


def _run(request, handler=_panel):
    return asyncio.run(api.auth_guard(request, handler))


def test_cliente_local_se_reconoce():
    assert api._client_is_local(_request())
    assert api._client_is_local(_request(remote="::1"))
    assert not api._client_is_local(_request(remote="192.168.1.50"))


def test_en_local_el_panel_se_abre_sin_token():
    resp = _run(_request())
    assert resp.status == 200
    assert resp.cookies.get("sr_token").value == TOKEN


def test_desde_otra_maquina_el_panel_pide_token():
    with pytest.raises(web.HTTPFound) as exc:
        _run(_request(remote="192.168.1.50"))
    assert exc.value.location == "/login"


def test_desde_otra_maquina_con_token_en_la_url_se_abre():
    resp = _run(_request(path=f"/?token={TOKEN}", remote="192.168.1.50"))
    assert resp.status == 200
    assert resp.cookies.get("sr_token").value == TOKEN


def test_desde_otra_maquina_con_cabecera_se_abre():
    resp = _run(_request(remote="192.168.1.50", headers={"X-SR-Token": TOKEN}))
    assert resp.status == 200


def test_la_api_sigue_pidiendo_token():
    with pytest.raises(web.HTTPUnauthorized):
        _run(_request("/api/state", remote="192.168.1.50"))
    with pytest.raises(web.HTTPUnauthorized):
        _run(_request("/api/state"))
    assert _run(_request("/api/state", headers={"X-SR-Token": TOKEN})).status == 200


def test_host_ajeno_desde_loopback_no_recibe_cookie():
    with pytest.raises(web.HTTPFound) as exc:
        _run(_request(headers={"Host": "evil.com:8085"}))
    assert exc.value.location == "/login"


async def _ok(_request: web.Request) -> web.Response:
    return web.Response(text="ok")


def _origin_request(method: str, headers: dict):
    return make_mocked_request(method, "/settings", headers=headers)


def test_origin_guard_bloquea_post_con_origin_ajeno():
    req = _origin_request("POST", {"Host": "127.0.0.1:8085", "Origin": "https://evil.example"})
    with pytest.raises(web.HTTPForbidden):
        asyncio.run(api.origin_guard(req, _ok))


def test_origin_guard_bloquea_cookie_sin_origin():
    req = _origin_request("POST", {"Host": "127.0.0.1:8085", "Cookie": f"sr_token={TOKEN}"})
    with pytest.raises(web.HTTPForbidden):
        asyncio.run(api.origin_guard(req, _ok))


def test_origin_guard_permite_mismo_origen_y_token_sin_origin():
    same = _origin_request("POST", {"Host": "127.0.0.1:8085", "Origin": "http://127.0.0.1:8085"})
    assert asyncio.run(api.origin_guard(same, _ok)).status == 200
    script = _origin_request("POST", {"Host": "127.0.0.1:8085", "X-SR-Token": TOKEN})
    assert asyncio.run(api.origin_guard(script, _ok)).status == 200


def _panel_app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "temp").mkdir()
    (tmp_path / "out").mkdir()
    cfg = ConfigManager(tmp_path / "config.yaml")
    cfg.data["paths"]["temp_dir"] = str(tmp_path / "temp")
    cfg.data["paths"]["output_dir"] = str(tmp_path / "out")
    cfg.save()
    mgr = SessionManager(asyncio.Queue())
    return wp.create_web_app(cfg, mgr, asyncio.Queue()), mgr


def test_csrf_flujo_real_cookie_del_panel_y_api(tmp_path, monkeypatch):
    async def run():
        app, mgr = _panel_app(tmp_path, monkeypatch)
        async with TestClient(TestServer(app)) as client:
            async with client.get("/") as resp:
                assert resp.status == 200
                assert resp.cookies.get("sr_token").value == TOKEN
            origin = str(client.make_url("/")).rstrip("/")

            # Mismo origen: basta la cookie que puso el panel.
            async with client.post(
                "/api/recording", json={"action": "start"},
                headers={"Origin": origin},
            ) as resp:
                assert resp.status == 200
                assert (await resp.json())["ok"] is True
            assert mgr.recording_enabled

            # Origen ajeno con la cookie del panel: 403 y sin efecto.
            async with client.post(
                "/api/recording", json={"action": "stop"},
                headers={"Origin": "https://evil.example"},
            ) as resp:
                assert resp.status == 403
            assert mgr.recording_enabled

            # Cookie sin Origin/Referer (CSRF clásico): 403.
            async with client.post("/api/recording", json={"action": "stop"}) as resp:
                assert resp.status == 403
            assert mgr.recording_enabled

            # Referer del propio panel: se acepta y equivale a mismo origen.
            async with client.post(
                "/api/recording", json={"action": "stop"},
                headers={"Referer": origin + "/settings"},
            ) as resp:
                assert resp.status == 200
            assert not mgr.recording_enabled

            # La app nativa manda el token en cabecera y no necesita Origin.
            client.session.cookie_jar.clear()
            async with client.post(
                "/api/recording", json={"action": "start"},
                headers={"X-SR-Token": TOKEN},
            ) as resp:
                assert resp.status == 200
            assert mgr.recording_enabled

            # GET de /api/ con origen ajeno también se rechaza.
            async with client.get(
                "/api/ping", headers={"Origin": "https://evil.example"},
            ) as resp:
                assert resp.status == 403

    asyncio.run(run())


def test_login_real_deja_cookie_utilizable_en_la_api(tmp_path, monkeypatch):
    async def run():
        app, mgr = _panel_app(tmp_path, monkeypatch)
        async with TestClient(TestServer(app)) as client:
            async with client.post(
                "/login", data={"token": TOKEN}, allow_redirects=False,
            ) as resp:
                assert resp.status == 302
                assert resp.cookies.get("sr_token").value == TOKEN
            origin = str(client.make_url("/")).rstrip("/")
            async with client.post(
                "/api/recording", json={"action": "start"},
                headers={"Origin": origin},
            ) as resp:
                assert resp.status == 200
            assert mgr.recording_enabled

    asyncio.run(run())
