"""Acceso al panel: en local se abre solo; desde otra máquina hace falta el token."""
from __future__ import annotations

import asyncio

from aiohttp import web
from aiohttp.test_utils import make_mocked_request
import pytest

import api
from core import auth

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
