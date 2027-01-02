"""Resumen de posts por modelo (total/descargados/faltantes), aviso y tabla en el perfil."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from core import i18n, posts
from core.posts import PostsState, post_dirs


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)


@pytest.fixture(autouse=True)
def _spanish():
    before = i18n.get_language()
    i18n.set_language("es")
    yield
    i18n.set_language(before)


JPEG = b"\xff\xd8\xff\xe0" + b"x" * 32 + b"\xff\xd9"


class _Content:
    def __init__(self, data: bytes):
        self.data = data

    async def iter_chunked(self, _size: int):
        yield self.data


class _Resp:
    def __init__(self, data: bytes, status: int = 200, content_type: str = "image/jpeg"):
        self.status = status
        self.headers = {"Content-Type": content_type}
        self.content = _Content(data)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeSession:
    def __init__(self, mapping):
        self.mapping = mapping

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        return _Resp(self.mapping.get(url, b""))


def test_model_posts_summary_cuenta_existentes_y_faltantes(tmp_path):
    output = tmp_path / "rec"
    dirs = post_dirs(output, "Model")
    dirs["video"].mkdir(parents=True)
    dirs["image"].mkdir(parents=True)
    dirs["avatar"].mkdir(parents=True)
    (dirs["video"] / "v1.mp4").write_bytes(b"ftyp")
    (dirs["image"] / "p1.jpg").write_bytes(JPEG)
    (dirs["avatar"] / "a.jpg").write_bytes(JPEG)

    state = PostsState(tmp_path / ".posts_state.json")
    key = "stripchat::model"
    state.set_item(key, "video:1", {"path": "Model/Posts/Videos/v1.mp4", "kind": "video"})
    state.set_item(key, "video:2", {"path": "Model/Posts/Videos/borrado.mp4", "kind": "video"})
    state.set_item(key, "photo:1", {"path": "Model/Posts/Images/p1.jpg", "kind": "photo"})
    state.set_item(key, "photo:2", {"path": "Model/Posts/Images/falta.jpg", "kind": "photo"})
    state.set_item(key, "photo:3", {"path": "Model/Posts/Images/falta2.jpg", "kind": "photo"})
    state.set_avatar(key, {"path": "Model/Profile-Picture/a.jpg", "url": "https://cdn/a.jpg"})

    summary = posts.model_posts_summary(state, key, output)
    assert summary["videos"] == {"total": 2, "downloaded": 1, "missing": 1}
    assert summary["images"] == {"total": 3, "downloaded": 1, "missing": 2}
    assert summary["avatars"] == {"total": 1, "downloaded": 1, "missing": 0}

    # Otra modelo sin índice o con el avatar borrado no mezcla cuentas.
    (dirs["avatar"] / "a.jpg").unlink()
    summary = posts.model_posts_summary(state, key, output)
    assert summary["avatars"] == {"total": 1, "downloaded": 0, "missing": 1}
    empty = posts.model_posts_summary(state, "chaturbate::nadie", output)
    assert empty == {
        "videos": {"total": 0, "downloaded": 0, "missing": 0},
        "images": {"total": 0, "downloaded": 0, "missing": 0},
        "avatars": {"total": 0, "downloaded": 0, "missing": 0},
    }


def test_redescargar_borrados_no_cuenta_doble_en_el_resumen(tmp_path, monkeypatch):
    output = tmp_path / "rec"
    photo_url = "https://cdn.example/p1.jpg"
    conn = SimpleNamespace(session=_FakeSession({photo_url: JPEG}))

    async def fake_fetch(_conn, _platform, _username):
        return {
            "ok": True,
            "avatar_url": "",
            "posts": [{"id": "photo:1", "kind": "photo", "url": photo_url}],
        }

    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    state = PostsState(tmp_path / ".posts_state.json")
    settings = {
        "timezone_offset_hours": 0,
        "timezone_label": "+00_00",
        "filename_template": "{model_username}-{platform}-{DateTime}",
    }
    key = "stripchat::model"

    async def run(redownload=False):
        s = {**settings, "posts_redownload_missing": redownload}
        return await posts.sync_model_posts(
            {"stripchat": conn}, "Stripchat", "Model", key, {}, s, output, state, "ffmpeg",
        )

    assert asyncio.run(run())["photos"] == 1
    first = posts.model_posts_summary(state, key, output)
    assert first["images"] == {"total": 1, "downloaded": 1, "missing": 0}

    # Borrado local: falta, pero el índice sigue siendo una sola entrada.
    [p.unlink() for p in post_dirs(output, "Model")["image"].iterdir()]
    missing = posts.model_posts_summary(state, key, output)
    assert missing["images"] == {"total": 1, "downloaded": 0, "missing": 1}

    # Re-descarga del borrado (dos veces): vuelve a estar descargado sin duplicar total ni contadores.
    for _ in range(2):
        [p.unlink() for p in post_dirs(output, "Model")["image"].iterdir()]
        assert asyncio.run(run(redownload=True))["photos"] == 1
        summary = posts.model_posts_summary(state, key, output)
        assert summary["images"] == {"total": 1, "downloaded": 1, "missing": 0}
    assert len(list(post_dirs(output, "Model")["image"].iterdir())) == 1


def _summary(videos=0, images=0, avatars=0):
    return {
        "videos": {"total": videos, "downloaded": 0, "missing": videos},
        "images": {"total": images, "downloaded": 0, "missing": images},
        "avatars": {"total": avatars, "downloaded": 0, "missing": avatars},
    }


def test_warn_missing_posts_solo_al_cambiar(capsys):
    seen: dict = {}
    posts.warn_missing_posts(seen, "stripchat::model", "Model", _summary(videos=2, images=1))
    out = capsys.readouterr().out
    assert out.startswith("[aviso] Posts de Model:") and "2" in out and len(out.splitlines()) == 1

    # Misma firma de faltantes: no repite el aviso.
    posts.warn_missing_posts(seen, "stripchat::model", "Model", _summary(videos=2, images=1))
    assert capsys.readouterr().out == ""

    # Cambian los faltantes: avisa de nuevo.
    posts.warn_missing_posts(seen, "stripchat::model", "Model", _summary(videos=2, images=2))
    out = capsys.readouterr().out
    assert out.startswith("[aviso]") and len(out.splitlines()) == 1

    # Sin faltantes se limpia; si vuelven a faltar, se avisa otra vez.
    posts.warn_missing_posts(seen, "stripchat::model", "Model", _summary())
    assert capsys.readouterr().out == ""
    posts.warn_missing_posts(seen, "stripchat::model", "Model", _summary(videos=2, images=2))
    assert capsys.readouterr().out.startswith("[aviso]")


def test_posts_loop_avisa_de_faltantes_tras_la_descarga(tmp_path, monkeypatch, capsys):
    models = [
        SimpleNamespace(key="chaturbate::model", platform="Chaturbate", username="Model",
                        enabled=True, settings={}),
    ]

    class _Store:
        def reload_if_changed(self):
            pass

        def all(self):
            return models

    state = PostsState(tmp_path / ".state.json")
    state.set_item("chaturbate::model", "photo:1",
                   {"path": "Model/Posts/Images/borrada.jpg", "kind": "photo"})
    monkeypatch.setattr(posts.models_store, "get_store", lambda: _Store())
    monkeypatch.setattr(posts, "PostsState", lambda: state)
    config = SimpleNamespace(
        data={
            "settings": {"download_posts": True,
                         "filename_template": "{model_username}-{platform}-{DateTime}"},
            "paths": {"output_dir": str(tmp_path / "rec"), "ffmpeg_path": "ffmpeg"},
        },
        reload=lambda: None,
    )
    session_mgr = SimpleNamespace(state=SimpleNamespace(focus_models=set()))
    stop = asyncio.Event()

    async def fake_sync(*args, **kwargs):
        stop.set()
        return {"ok": True, "photos": 0, "videos": 0, "avatar": False}

    monkeypatch.setattr(posts, "sync_model_posts", fake_sync)

    async def run():
        await posts.posts_loop(config, {}, session_mgr, stop, interval_sec=900,
                               initial_delay=0, poll_interval=0, pacing=0)

    asyncio.run(run())
    out = capsys.readouterr().out
    assert "[aviso] Posts de Model:" in out and "1" in out


def test_api_posts_summary_devuelve_conteos_del_indice(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    import web_panel as wp
    from core import auth
    from core.config_manager import ConfigManager
    from core.session_manager import SessionManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    output = tmp_path / "rec"
    dirs = post_dirs(output, "Model")
    dirs["video"].mkdir(parents=True)
    (dirs["video"] / "v1.mp4").write_bytes(b"ftyp")
    state = PostsState(tmp_path / ".posts_state.json")
    key = "stripchat::model"
    state.set_item(key, "video:1", {"path": "Model/Posts/Videos/v1.mp4", "kind": "video"})
    state.set_item(key, "video:2", {"path": "Model/Posts/Videos/falta.mp4", "kind": "video"})
    state.set_item(key, "photo:1", {"path": "Model/Posts/Images/falta.jpg", "kind": "photo"})
    state.set_avatar(key, {"path": "Model/Profile-Picture/falta.jpg", "url": "https://cdn/a.jpg"})
    state.save()

    cfg = ConfigManager(tmp_path / "config.yaml")
    cfg.data["paths"]["output_dir"] = str(output)
    monkeypatch.setattr(cfg, "reload", lambda: cfg.data)
    mgr = SessionManager(asyncio.Queue())
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}

    async def run():
        app = wp.create_web_app(cfg, mgr, asyncio.Queue())
        async with TestClient(TestServer(app)) as client:
            resp = await client.get(
                "/api/posts/summary?model=stripchat::Model&user=Model", headers=headers,
            )
            return resp.status, await resp.json()

    status, data = asyncio.run(run())
    assert status == 200 and data.get("ok") is True
    assert data["videos"] == {"total": 2, "downloaded": 1, "missing": 1}
    assert data["images"] == {"total": 1, "downloaded": 0, "missing": 1}
    assert data["avatars"] == {"total": 1, "downloaded": 0, "missing": 1}


def test_modelview_muestra_tabla_resumen_y_aviso_con_i18n_en_es():
    root = Path(__file__).resolve().parent.parent
    view = (root / "app/src/lib/views/ModelView.svelte").read_text(encoding="utf-8")
    api_ts = (root / "app/src/lib/api.ts").read_text(encoding="utf-8")
    en = (root / "app/src/lib/locales/en.ts").read_text(encoding="utf-8")
    es = (root / "app/src/lib/locales/es.ts").read_text(encoding="utf-8")

    assert "/api/posts/summary" in view
    assert "<table" in view and "model.postsVideos" in view
    assert "model.postsImages" in view and "model.postsAvatars" in view
    assert "model.postsTotal" in view and "model.postsDownloaded" in view
    assert "model.postsMissing" in view and "model.postsMissingWarn" in view
    assert "PostsSummary" in api_ts
    for key in (
        "model.postsSummary", "model.postsVideos", "model.postsImages",
        "model.postsAvatars", "model.postsTotal", "model.postsDownloaded",
        "model.postsMissing", "model.postsMissingWarn",
    ):
        assert f'"{key}"' in en and f'"{key}"' in es
