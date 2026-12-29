"""Comprobaciones de las defensas añadidas tras la auditoría (rutas, token, limpieza)."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

from core import auth, favorites
from core.config_manager import ConfigManager
from core.library import Video, apply_cleanup, list_videos
from core.models_store import ModelsStore
from core.names import safe_component, valid_username


@pytest.fixture(autouse=True)
def _favorites_in_tmp(tmp_path, monkeypatch):
    # favorites.json es relativo al directorio de trabajo: cada test usa el suyo.
    monkeypatch.setattr(favorites, "FILE", tmp_path / "favorites.json")


@pytest.mark.parametrize("bad", ["../../evil", "../x", "a/b", "a\\b", "", "  ", "x" * 65, "a\x00b"])
def test_invalid_usernames_rejected(bad):
    assert not valid_username(bad)


@pytest.mark.parametrize("good", ["saylunaa", "_hidden_gem_", "CIEL-DOUCE", "lilith_gray9", "a.b"])
def test_valid_usernames_accepted(good):
    assert valid_username(good)


def test_safe_component_never_escapes():
    assert safe_component("../../evil") == "evil"
    assert safe_component("..") == "modelo"
    assert safe_component(" ") == "modelo"
    assert "/" not in safe_component("a/b")
    assert "\\" not in safe_component("a\\b")


def test_format_session_name_stays_in_folder(tmp_path):
    cm = ConfigManager(tmp_path / "config.yaml")
    name = cm.format_session_name("../../evil", "../Chaturbate", datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
    assert name.startswith("evil-Chaturbate-")
    assert "/" not in name and "\\" not in name and ".." not in name


def test_models_store_rejects_unsafe_names(tmp_path):
    store = ModelsStore(tmp_path / "models.yaml")
    with pytest.raises(ValueError):
        store.add("Chaturbate", "../evil")
    with pytest.raises(ValueError):
        store.add("../Chaturbate", "user")
    assert store.all() == []


def test_models_store_skips_unsafe_entries_on_import(tmp_path):
    store = ModelsStore(tmp_path / "models.yaml")
    added, skipped = store.import_models({"models": [
        {"platform": "Chaturbate", "username": "good"},
        {"platform": "Chaturbate", "username": "../../evil"},
    ]})
    assert added == 1
    assert skipped == 0
    assert [m.username for m in store.all()] == ["good"]


def _session_file(out: Path, user: str = "user", platform: str = "Chaturbate") -> Path:
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{user}-{platform}-2026-01-01T10_00_00+01_00.mp4"
    p.write_bytes(b"x" * 128)
    return p


def test_apply_cleanup_deletes_only_unchanged_videos(tmp_path):
    out, tmp = tmp_path / "out", tmp_path / "tmp"
    tmp.mkdir()
    p = _session_file(out)
    v = next(v for v in list_videos(out) if v.path == p)

    # El tamaño cambió respecto al plan: no se borra.
    p.write_bytes(b"x" * 256)
    assert apply_cleanup([(v, "prueba")], out, tmp) == (0, 0)
    assert p.exists()

    v = next(v for v in list_videos(out) if v.path == p)
    assert apply_cleanup([(v, "prueba")], out, tmp) == (1, 256)
    assert not p.exists()


def test_apply_cleanup_refuses_paths_outside_library(tmp_path):
    out, other, tmp = tmp_path / "out", tmp_path / "other", tmp_path / "tmp"
    tmp.mkdir()
    out.mkdir()
    p = _session_file(other)
    v = Video(p, "chaturbate::user", 0.0, p.stat().st_size)
    assert apply_cleanup([(v, "prueba")], out, tmp) == (0, 0)
    assert p.exists()


def test_apply_cleanup_respects_new_favorites(tmp_path):
    out, tmp = tmp_path / "out", tmp_path / "tmp"
    tmp.mkdir()
    p = _session_file(out)
    v = next(v for v in list_videos(out) if v.path == p)
    favorites.set_fav(p.name, True)
    try:
        assert apply_cleanup([(v, "prueba")], out, tmp) == (0, 0)
        assert p.exists()
    finally:
        favorites.set_fav(p.name, False)


def test_engine_token_roundtrip(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "config.yaml")
    monkeypatch.setattr(auth, "_TOKEN", "")
    tok = auth.load_or_create(cfg)
    assert len(tok) >= 32
    assert (tmp_path / ".engine_token").read_text(encoding="utf-8") == tok
    assert auth.matches(tok)
    assert not auth.matches("otro")


def test_short_env_token_is_ignored(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "config.yaml")
    monkeypatch.setattr(auth, "_TOKEN", "")
    monkeypatch.setenv("SR_ENGINE_TOKEN", "corto")
    tok = auth.load_or_create(cfg)
    assert tok != "corto" and len(tok) >= 32


def test_token_file_is_private(tmp_path, monkeypatch):
    import os
    import stat

    cfg = ConfigManager(tmp_path / "config.yaml")
    monkeypatch.setattr(auth, "_TOKEN", "")
    monkeypatch.delenv("SR_ENGINE_TOKEN", raising=False)
    auth.load_or_create(cfg)
    if os.name != "nt":
        mode = stat.S_IMODE((tmp_path / ".engine_token").stat().st_mode)
        assert mode == 0o600


def test_redact_url_hides_credentials_and_query():
    from core.url_safety import redact_url

    assert redact_url("https://user:pass@cdn.example/live/user.m3u8?token=abc&exp=1#frag") == (
        "https://cdn.example/live/user.m3u8")
    assert redact_url("https://discord.com/api/webhooks/123/secret?wait=1") == (
        "https://discord.com/api/webhooks/123/secret")


def test_remote_url_blocks_local_destinations():
    import api

    assert not asyncio.run(api._safe_remote_url("http://127.0.0.1/x.m3u8"))
    assert not asyncio.run(api._safe_remote_url("http://localhost/x.m3u8"))
    assert not asyncio.run(api._safe_remote_url("http://192.168.1.10/x.m3u8"))
    assert not asyncio.run(api._safe_remote_url("file:///etc/passwd"))
    assert asyncio.run(api._safe_remote_url("https://8.8.8.8/x.m3u8"))


def test_update_manifest_is_public(monkeypatch):
    """El plugin de actualización de Tauri no puede mandar el token: el manifiesto es público."""
    import api
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    monkeypatch.setattr(auth, "_TOKEN", "x" * 32)

    async def run():
        app = web.Application(middlewares=[api.auth_guard])
        app.router.add_get("/api/updates/latest.json", lambda r: web.json_response({"version": "1"}))
        app.router.add_get("/api/state", lambda r: web.json_response({"ok": True}))
        async with TestClient(TestServer(app)) as client:
            async with client.get("/api/updates/latest.json") as resp:
                assert resp.status == 200
            async with client.get("/api/state") as resp:
                assert resp.status == 401

    asyncio.run(run())
