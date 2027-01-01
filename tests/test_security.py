"""Comprobaciones de las defensas añadidas tras la auditoría (rutas, token, limpieza)."""
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen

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
    # The last path segment of Discord/Slack webhooks is the secret itself:
    # keeping it exposed the token in logs and diagnostics.
    assert redact_url("https://discord.com/api/webhooks/123/secret?wait=1") == (
        "https://discord.com/api/webhooks/123/[redacted]")
    assert redact_url("https://discordapp.com/api/v10/webhooks/123/secret") == (
        "https://discordapp.com/api/v10/webhooks/123/[redacted]")
    assert redact_url("https://hooks.slack.com/services/T000/B000/XXXX") == (
        "https://hooks.slack.com/services/T000/B000/[redacted]")


def test_webhook_error_log_hides_path_secret(capsys):
    from core import webhooks

    url = "https://discord.com/api/webhooks/123/SUPERSECRETO"

    class Session:
        def post(self, *args, **kwargs):
            raise RuntimeError(f"cannot connect to {url}")

    async def run():
        return await webhooks.send(Session(), url, "", "title", "message")

    assert asyncio.run(run()) is False
    out = capsys.readouterr().out
    assert "SUPERSECRETO" not in out
    assert "https://discord.com/api/webhooks/123/[redacted]" in out


def test_diagnostics_redacts_webhook_path_secrets(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    import web_panel as wp
    from core import log_buffer
    from core.session_manager import SessionManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    cfg = ConfigManager(tmp_path / "config.yaml")
    cfg.data["settings"]["webhook_url"] = "https://discord.com/api/webhooks/123/secret"
    cfg.save()
    mgr = SessionManager(asyncio.Queue())
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}
    log_buffer.reset_for_tests()
    log_buffer._lines.append((
        "12:00:00", "error",
        "[!] Webhook: HTTP 404 de https://discord.com/api/webhooks/123/SUPERSECRETO",
    ))
    log_buffer._lines.append((
        "12:00:01", "error",
        "[!] Webhook: no se pudo enviar a "
        "https://hooks.slack.com/services/T1/B2/SLACKSECRETO: boom",
    ))

    async def run():
        app = wp.create_web_app(cfg, mgr, asyncio.Queue())
        async with TestClient(TestServer(app)) as client:
            async with client.get("/api/diagnostics", headers=headers) as resp:
                assert resp.status == 200
                return await resp.json()

    try:
        data = asyncio.run(run())
    finally:
        log_buffer.reset_for_tests()
    blob = json.dumps(data)
    assert "SUPERSECRETO" not in blob
    assert "SLACKSECRETO" not in blob
    assert "https://discord.com/api/webhooks/123/[redacted]" in blob
    assert data["settings"]["webhook_url"] == "[redacted]"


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


# --- H-04: validación SSRF por salto y URLs embebidas en listas HLS ---

_JPEG = b"\xff\xd8\xff\xe0" + b"x" * 32 + b"\xff\xd9"
_MP4 = b"\x00\x00\x00\x18ftypmp42" + b"x" * 64
_TS = (b"\x47" + b"\x00" * 187) * 2


def _host_is_public(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return host not in {
        "localhost", "127.0.0.1", "::1", "169.254.169.254", "192.168.1.10",
    } and not host.startswith(("127.", "10.", "192.168.", "169.254."))


class _Body:
    def __init__(self, data: bytes):
        self.data = data

    async def iter_chunked(self, _size: int):
        if self.data:
            yield self.data


class _Resp:
    def __init__(self, status: int = 200, headers: dict | None = None,
                 body: bytes = b"", content_type: str = "application/octet-stream"):
        self.status = status
        self.headers = dict(headers or {})
        if content_type and "Content-Type" not in self.headers:
            self.headers["Content-Type"] = content_type
        self.content_type = content_type
        self._body = body
        self.content = _Body(body)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def read(self) -> bytes:
        return self._body

    async def text(self, *args, **kwargs) -> str:
        charset = "utf-8"
        for part in str(self.headers.get("Content-Type", "")).split(";")[1:]:
            key, _, value = part.strip().partition("=")
            if key.lower() == "charset" and value:
                charset = value.strip().strip("\"'")
        try:
            return self._body.decode(charset, "replace")
        except LookupError:
            return self._body.decode("utf-8", "replace")

    async def json(self, content_type=None):
        return json.loads(self._body.decode("utf-8"))


class _FollowingSession:
    """Simula aiohttp/curl: si allow_redirects no es False, sigue el 302 por su cuenta."""

    def __init__(self, redirects: dict[str, str], handler):
        self.redirects = redirects
        self.handler = handler
        self.calls: list[str] = []

    def get(self, url, headers=None, timeout=None, allow_redirects=True, **kwargs):
        self.calls.append(url)
        current = url
        for _ in range(5):
            location = self.redirects.get(current)
            if location:
                if not allow_redirects:
                    return _Resp(302, headers={"Location": location})
                current = urljoin(current, location)
                self.calls.append(current)
                continue
            return self.handler(current)
        return _Resp(500)


@pytest.mark.parametrize("target", [
    "http://127.0.0.1/secret.jpg",
    "http://192.168.1.10/secret.jpg",
    "http://169.254.169.254/latest/meta-data/secret.jpg",
])
def test_posts_download_blocks_redirect_to_private_loopback_or_metadata(monkeypatch, target):
    from core import posts

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {"https://cdn.example/a.jpg": target},
        lambda _url: _Resp(200, body=_JPEG, content_type="image/jpeg"),
    )
    conn = SimpleNamespace(session=session, headers={})
    assert asyncio.run(posts._download_image_bytes(conn, "https://cdn.example/a.jpg")) is None
    assert session.calls == ["https://cdn.example/a.jpg"]


def test_posts_download_follows_public_redirect(monkeypatch):
    from core import posts

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {"https://cdn.example/a.jpg": "https://8.8.8.8/real.jpg"},
        lambda url: _Resp(200, body=_JPEG, content_type="image/jpeg") if "8.8.8.8" in url
        else _Resp(404),
    )
    conn = SimpleNamespace(session=session, headers={})
    assert asyncio.run(posts._download_image_bytes(conn, "https://cdn.example/a.jpg")) == _JPEG
    assert session.calls == ["https://cdn.example/a.jpg", "https://8.8.8.8/real.jpg"]


def test_profiles_avatar_blocks_redirect_to_private(monkeypatch, tmp_path):
    from core import profiles

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(profiles, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {"https://cdn.example/a.jpg": "http://127.0.0.1/secret.jpg"},
        lambda _url: _Resp(200, body=_JPEG, content_type="image/jpeg"),
    )
    conn = SimpleNamespace(session=session, headers={})
    dest = tmp_path / "avatar.jpg"
    asyncio.run(profiles._download_avatar(conn, "https://cdn.example/a.jpg", dest))
    assert not dest.exists()
    assert session.calls == ["https://cdn.example/a.jpg"]


def test_profiles_media_blocks_redirect_to_private(monkeypatch, tmp_path):
    from core import profiles

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(profiles, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {"https://cdn.example/p.jpg": "http://169.254.169.254/secret.jpg"},
        lambda _url: _Resp(200, body=_JPEG, content_type="image/jpeg"),
    )
    conn = SimpleNamespace(session=session, headers={})
    dest = tmp_path / "photo.jpg"
    assert asyncio.run(profiles._download_media(conn, "https://cdn.example/p.jpg", dest)) is False
    assert not dest.exists()
    assert session.calls == ["https://cdn.example/p.jpg"]


def test_profiles_video_blocks_redirect_to_private(monkeypatch, tmp_path):
    from core import profiles

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(profiles, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {"https://cdn.example/v.mp4": "http://127.0.0.1/secret.mp4"},
        lambda _url: _Resp(200, body=_MP4, content_type="video/mp4"),
    )
    conn = SimpleNamespace(session=session, headers={})
    dest = tmp_path / "video.mp4"
    assert asyncio.run(profiles._download_video(conn, "https://cdn.example/v.mp4", dest)) is False
    assert not dest.exists()
    assert session.calls == ["https://cdn.example/v.mp4"]


def test_amateurtv_fetch_text_blocks_redirect_to_private(monkeypatch):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    browser_calls = []

    async def no_browser(*args, **kwargs):
        browser_calls.append(1)
        return None

    session = _FollowingSession(
        {"https://cdn.example/live.m3u8": "http://127.0.0.1/secret.m3u8"},
        lambda _url: _Resp(200, body=b"#EXTM3U\n", content_type="application/vnd.apple.mpegurl"),
    )
    platform = AmateurTVPlatform(session, {})
    platform.api_min_interval = 0
    monkeypatch.setattr(platform, "_browser_fetch", no_browser)
    assert asyncio.run(platform._fetch_text("https://cdn.example/live.m3u8")) is None
    assert session.calls == ["https://cdn.example/live.m3u8"]
    assert browser_calls == []


def test_base_media_fetch_async_blocks_redirect_to_private(monkeypatch):
    import platforms.base as base_module
    from platforms.base import BasePlatform

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)
    monkeypatch.setattr(base_module, "SyncBrowserSession", None)
    monkeypatch.setattr(base_module, "BrowserSession", None)
    session = _FollowingSession(
        {"https://cdn.example/seg.ts": "http://169.254.169.254/secret"},
        lambda _url: _Resp(200, body=_TS, content_type="video/mp2t"),
    )

    class Plat(BasePlatform):
        def __init__(self):
            self.session = session
            self.settings = {}
            self.headers = {"User-Agent": "test"}
            self._browser_session = None

        async def get_stream_url(self, username):
            return None

    status, ctype, body = asyncio.run(Plat()._media_fetch("https://cdn.example/seg.ts"))
    assert (status, ctype, body) == (0, "", b"")
    assert session.calls == ["https://cdn.example/seg.ts"]


def _poll_platform(base_module, handler):
    class Plat(base_module.BasePlatform):
        def __init__(self):
            self.session = None
            self.settings = {}
            self.headers = {}
            self._mouflon_secret = None
            self.calls: list[str] = []

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            self.calls.append(url)
            return await handler(url)

    return Plat()


@pytest.mark.parametrize("playlist", [
    "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:1\n"
    "#EXTINF:2,\nhttp://127.0.0.1/seg.ts\n",
    "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:1\n"
    '#EXT-X-KEY:METHOD=AES-128,URI="http://169.254.169.254/key.bin"\n'
    "#EXTINF:2,\nseg.ts\n",
])
def test_hls_poll_rejects_private_segment_or_key(tmp_path, monkeypatch, playlist):
    import platforms.base as base_module

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)
    segments = []

    async def handler(url: str):
        if url.endswith(".m3u8"):
            return 200, "application/vnd.apple.mpegurl", playlist.encode()
        segments.append(url)
        return 200, "video/mp2t", _TS

    plat = _poll_platform(base_module, handler)
    count = asyncio.run(plat._poll_playlist(
        "https://cdn.example/live.m3u8", tmp_path / "video",
        grace_period=0.05, poll_interval=0.01,
    ))
    assert count == 0
    assert segments == []


def test_hls_poll_allows_public_segments_and_keys(tmp_path, monkeypatch):
    import platforms.base as base_module

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)
    playlist = (
        "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:1\n"
        '#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n'
        "#EXTINF:2,\nseg.ts\n"
    )
    segments = []

    async def handler(url: str):
        if url.endswith(".m3u8"):
            return 200, "application/vnd.apple.mpegurl", playlist.encode()
        segments.append(url)
        return 200, "video/mp2t", _TS

    plat = _poll_platform(base_module, handler)
    count = asyncio.run(plat._poll_playlist(
        "https://cdn.example/live.m3u8", tmp_path / "video",
        grace_period=0.12, poll_interval=0.01,
    ))
    assert count == 1
    assert segments == ["https://cdn.example/seg.ts"]


def test_hls_embedded_urls_single_quoted_uri_is_detected_and_blocked():
    from core import url_safety

    playlist = (
        "#EXTM3U\n"
        "#EXT-X-KEY:METHOD=AES-128,URI='http://127.0.0.1/key.bin'\n"
        "#EXTINF:2,\nseg.ts\n"
    )
    urls = url_safety.hls_embedded_urls(playlist, "https://cdn.example/live.m3u8")
    assert "http://127.0.0.1/key.bin" in urls
    assert "https://cdn.example/seg.ts" in urls

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    assert not asyncio.run(
        url_safety.hls_playlist_urls_allowed(
            playlist, "https://cdn.example/live.m3u8", validate=fake_safe
        )
    )


def test_hls_embedded_urls_single_quoted_public_uri_allowed():
    from core import url_safety

    playlist = (
        "#EXTM3U\n"
        "#EXT-X-KEY:METHOD=AES-128,URI='https://cdn.example/key.bin'\n"
        "#EXTINF:2,\nseg.ts\n"
    )
    assert url_safety.hls_embedded_urls(playlist, "https://cdn.example/live.m3u8") == [
        "https://cdn.example/key.bin",
        "https://cdn.example/seg.ts",
    ]


def test_hls_rewrite_makes_all_embedded_urls_absolute():
    from core import url_safety

    playlist = (
        "#EXTM3U\n"
        "#EXT-X-KEY:METHOD=AES-128,URI='key.bin'\n"
        '#EXT-X-MAP:URI="init.mp4"\n'
        "#EXTINF:2,\nseg.ts\n"
        "#EXT-X-MOUFLON:URI:variant.m3u8\n"
    )
    out = url_safety.rewrite_hls_playlist_urls(playlist, "https://cdn.example/a/live.m3u8")
    assert "URI=\"https://cdn.example/a/key.bin\"" in out
    assert 'URI="https://cdn.example/a/init.mp4"' in out
    assert "\nhttps://cdn.example/a/seg.ts\n" in out
    assert "\n#EXT-X-MOUFLON:URI:https://cdn.example/a/variant.m3u8\n" in out
    assert url_safety.hls_embedded_urls(out, "https://cdn.example/a/live.m3u8") == [
        "https://cdn.example/a/key.bin",
        "https://cdn.example/a/init.mp4",
        "https://cdn.example/a/seg.ts",
        "https://cdn.example/a/variant.m3u8",
    ]


def test_amateurtv_record_hls_rejects_private_segment_before_ffmpeg(monkeypatch, tmp_path):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    platform = AmateurTVPlatform(None, {"ffmpeg_path": "ffmpeg"})

    async def fake_fetch(_url: str) -> str:
        return (
            "#EXTM3U\n"
            '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="http://127.0.0.1/key.bin"\n'
            "#EXTINF:2,\nseg.m4s\n"
        )

    monkeypatch.setattr(platform, "_fetch_text", fake_fetch)
    spawned = []

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        raise AssertionError("ffmpeg no debería arrancar con una lista peligrosa")

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(platform._record_hls("https://cdn.example/live.m3u8", tmp_path, None))
    assert spawned == []


def _fake_ffmpeg_writes_mp4(ffmpeg_calls):
    def fake_ffmpeg(ffmpeg_bin, url, tmp, referer):
        ffmpeg_calls.append(url)
        Path(tmp).write_bytes(_MP4)
        return True
    return fake_ffmpeg


_DASH_REJECT_CASES = [
    (
        "baseurl-loopback",
        "https://cdn.example/video.mpd",
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<BaseURL>http://127.0.0.1/</BaseURL>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "segmenttemplate-media-metadata",
        "https://cdn.example/video.mpd",
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<SegmentTemplate media="http://169.254.169.254/seg-$Number$.m4s" '
        b'initialization="https://cdn.example/init.mp4"/>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "segmentlist-sourceurl-private",
        "https://cdn.example/video.mpd",
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<SegmentList><Initialization sourceURL="http://192.168.1.10/init.mp4"/>'
        b'<SegmentURL media="seg.m4s"/></SegmentList>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "segmenturl-media-loopback",
        "https://cdn.example/video.mpd",
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<SegmentList><Initialization sourceURL="init.mp4"/>'
        b'<SegmentURL media="http://127.0.0.1/seg.m4s"/></SegmentList>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "no-extension-mpd",
        "https://cdn.example/media/12345",
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<BaseURL>http://169.254.169.254/latest/</BaseURL>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "prefixed-root-mpd-private-baseurl",
        "https://cdn.example/video.mpd",
        b'<d:MPD xmlns:d="urn:mpeg:dash:schema:mpd:2011">'
        b'<d:Period><d:AdaptationSet><d:Representation>'
        b'<d:BaseURL>http://127.0.0.1/</d:BaseURL>'
        b'</d:Representation></d:AdaptationSet></d:Period></d:MPD>',
    ),
    (
        "comment-before-root-mpd-private-baseurl",
        "https://cdn.example/media/12345",
        b'<!-- manifest -->'
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<BaseURL>http://169.254.169.254/latest/</BaseURL>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "lowercase-root-and-baseurl-with-dash-profile",
        "https://cdn.example/media/12345",
        b'<mpd profiles="urn:mpeg:dash:profile:isoff-live:2011">'
        b'<Period><AdaptationSet><Representation>'
        b'<baseurl>http://127.0.0.1:9/x/</baseurl>'
        b'</Representation></AdaptationSet></Period></mpd>',
    ),
    (
        "mixed-case-baseurl-element",
        "https://cdn.example/video.mpd",
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<BaseUrl>http://127.0.0.1:9/x/</BaseUrl>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "lowercase-segmenttemplate-private-media",
        "https://cdn.example/video.mpd",
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<segmenttemplate media="http://127.0.0.1:9/x/init.mp4" '
        b'initialization="https://cdn.example/init.mp4"/>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "mixed-case-segmentlist-private",
        "https://cdn.example/video.mpd",
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<SegmentList><initialization sourceURL="http://127.0.0.1/init.mp4"/>'
        b'<segmenturl MEDIA="http://127.0.0.1/seg.m4s"/></SegmentList>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "mpd-with-extm3u-comment-private-baseurl",
        "https://cdn.example/video.mpd",
        b'<!-- #EXTM3U -->'
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<BaseURL>http://127.0.0.1:9/x/</BaseURL>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "mpd-with-extm3u-comment-private-baseurl-no-extension",
        "https://cdn.example/media/12345",
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<!-- #EXTM3U -->'
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<BaseURL>http://127.0.0.1:9/x/</BaseURL>'
        b'</Representation></AdaptationSet></Period></MPD>',
    ),
    (
        "xlink-href-private-period",
        "https://cdn.example/video.mpd",
        b'<MPD xmlns:xlink="http://www.w3.org/1999/xlink"><Period '
        b'xlink:href="http://127.0.0.1/period.xml" xlink:actuate="onLoad"/>'
        b'</MPD>',
    ),
]


def _dash_mpd_bodies():
    depth = 18
    exponential = "<MPD>"
    for i in range(depth):
        exponential += f"<Period><BaseURL>a{i}/</BaseURL><BaseURL>b{i}/</BaseURL>"
    exponential += '<SegmentTemplate media="seg.m4s"/>' + "</Period>" * depth + "</MPD>"
    deep = "<MPD>" + "<Period>" * 3500 + "</Period>" * 3500 + "</MPD>"
    padding = "<!-- " + ("A" * 65536) + " -->"
    return [
        ("xml-default-ns", '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"></MPD>'),
        ("xml-declaration", '<?xml version="1.0"?><MPD></MPD>'),
        ("xml-prefixed-root", '<d:MPD xmlns:d="urn:mpeg:dash:schema:mpd:2011"></d:MPD>'),
        ("xml-comment-before-root", '<!-- c --><MPD></MPD>'),
        ("lowercase-dash-profile", '<mpd profiles="urn:mpeg:dash:profile:isoff-live:2011"></mpd>'),
        ("mixed-case-root", '<MpD></MpD>'),
        ("dash-profile-mention", '<foo>dash:profile</foo>'),
        ("malformed-upper", '<MPD><Period>'),
        ("malformed-lower", '<mpd><Period>'),
        (
            "external-dtd-system",
            '<!DOCTYPE MPD SYSTEM "http://127.0.0.1/evil.dtd">'
            '<MPD><Period><AdaptationSet><Representation>'
            '<SegmentTemplate media="seg.m4s"/>'
            '</Representation></AdaptationSet></Period></MPD>',
        ),
        (
            "external-dtd-public",
            '<!DOCTYPE MPD PUBLIC "-//evil//DTD//EN" "http://127.0.0.1/evil.dtd">'
            '<MPD><Period><AdaptationSet><Representation>'
            '<SegmentTemplate media="seg.m4s"/>'
            '</Representation></AdaptationSet></Period></MPD>',
        ),
        (
            "entity-declaration",
            '<!DOCTYPE MPD [<!ENTITY u "http://127.0.0.1/seg.m4s">]>'
            '<MPD><Period><AdaptationSet><Representation>'
            '<SegmentTemplate media="&u;"/>'
            '</Representation></AdaptationSet></Period></MPD>',
        ),
        (
            "external-dtd-after-large-prefix",
            padding + '<!DOCTYPE MPD SYSTEM "http://127.0.0.1/evil.dtd">'
            '<MPD><Period><AdaptationSet><Representation>'
            '<SegmentTemplate media="seg.m4s"/>'
            '</Representation></AdaptationSet></Period></MPD>',
        ),
        (
            "prefixed-private-baseurl",
            '<d:MPD xmlns:d="urn:mpeg:dash:schema:mpd:2011">'
            '<d:Period><d:AdaptationSet><d:Representation>'
            '<d:BaseURL>http://127.0.0.1/</d:BaseURL>'
            '</d:Representation></d:AdaptationSet></d:Period></d:MPD>',
        ),
        (
            "xlink-href-private",
            '<MPD xmlns:xlink="http://www.w3.org/1999/xlink"><Period '
            'xlink:href="http://127.0.0.1/period.xml" xlink:actuate="onLoad"/>'
            '</MPD>',
        ),
        (
            "extm3u-comment-private-baseurl",
            '<!-- #EXTM3U --><MPD><Period><AdaptationSet><Representation>'
            '<BaseURL>http://127.0.0.1:9/x/</BaseURL>'
            '</Representation></AdaptationSet></Period></MPD>',
        ),
        (
            "nested-relative-baseurl",
            '<MPD><BaseURL>https://cdn2.example/x/</BaseURL>'
            '<Period><BaseURL>p/</BaseURL><AdaptationSet><BaseURL>a/</BaseURL>'
            '<Representation><BaseURL>r/</BaseURL>'
            '<SegmentTemplate media="seg-$Number$.m4s" initialization="init.mp4"/>'
            '</Representation></AdaptationSet></Period></MPD>',
        ),
        (
            "doctype-without-entities",
            '<!DOCTYPE MPD>'
            '<MPD><Period><AdaptationSet><Representation>'
            '<BaseURL>https://cdn.example/media/</BaseURL>'
            '<SegmentTemplate media="seg.m4s"/>'
            '</Representation></AdaptationSet></Period></MPD>',
        ),
        ("nested-baseurls-exponential", exponential),
        ("deeply-nested-manifest", deep),
    ]


@pytest.mark.parametrize("_name,url,manifest", _DASH_REJECT_CASES)
def test_posts_rejects_dash_urls_before_network_or_ffmpeg(monkeypatch, tmp_path, _name, url, manifest):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=manifest, content_type="application/dash+xml"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, url, tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert session.calls == []
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


@pytest.mark.parametrize("url", [
    "https://cdn.example/video.MPD",
    "https://cdn.example/video.mpd?token=1",
    "https://cdn.example/a/b/video.mpd?token=1&x=2",
    "https://cdn.example/video.MPD?token=abc",
])
def test_posts_rejects_dash_mpd_extension_variants_before_network_or_ffmpeg(monkeypatch, tmp_path, url):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=b"<MPD></MPD>", content_type="application/dash+xml"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, url, tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert session.calls == []
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


@pytest.mark.parametrize("url", [
    "https://cdn.example/media/12345",
    "https://cdn.example/media/",
    "https://cdn.example/page.html",
    "https://cdn.example/manifest.xml",
    "https://cdn.example/info.json",
    "https://cdn.example/live.ts",
    "https://cdn.example/seg.m4s",
    "https://cdn.example/video.webm",
    "https://cdn.example/live.m3u",
    "https://cdn.example/live.m3u?token=1",
])
def test_posts_rejects_unknown_extension_before_network_or_ffmpeg(monkeypatch, tmp_path, url):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=b"<MPD></MPD>", content_type="application/dash+xml"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, url, tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert session.calls == []
    assert ffmpeg_calls == []


@pytest.mark.parametrize("_name,manifest", _dash_mpd_bodies())
def test_posts_rejects_mpd_body_at_hls_url_before_ffmpeg(monkeypatch, tmp_path, _name, manifest):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=manifest.encode("utf-8"), content_type="text/plain"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert session.calls == ["https://cdn.example/live.m3u8"]
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


_MPD_UTF8 = (
    b'<MPD><Period><AdaptationSet><Representation>'
    b'<BaseURL>http://127.0.0.1:9/x/</BaseURL>'
    b'</Representation></AdaptationSet></Period></MPD>'
)


@pytest.mark.parametrize("url,content_type", [
    ("https://cdn.example/video.mp4", "video/mp4; charset=utf-16"),
    ("https://cdn.example/live.m3u8", "text/plain; charset=utf-16"),
    ("https://cdn.example/video.mp4", "text/plain; charset=utf-16"),
])
def test_posts_rejects_mpd_bytes_with_misleading_charset_before_ffmpeg(
    monkeypatch, tmp_path, url, content_type,
):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=_MPD_UTF8, content_type=content_type),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, url, tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


@pytest.mark.parametrize("url", [
    "https://cdn.example/live.m3u8",
    "https://cdn.example/video.mp4",
])
def test_posts_rejects_mpd_after_leading_garbage_before_ffmpeg(monkeypatch, tmp_path, url):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "safe_remote_url", fake_safe)
    body = b"garbage before xml " + _MPD_UTF8
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=body, content_type="video/mp4"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, url, tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


@pytest.mark.parametrize("url", [
    "https://cdn.example/live.m3u8",
    "https://cdn.example/video.mp4",
])
@pytest.mark.parametrize("body", [
    b"<html><body>error</body></html>",
    b'{"error": "not found"}',
    b"plain text that is not a manifest",
    b"<!-- comment -->#EXTM3U\n#EXTINF:2,\nseg.ts\n",
])
def test_posts_rejects_non_hls_non_mp4_body_before_ffmpeg(monkeypatch, tmp_path, url, body):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=body, content_type="video/mp4"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, url, tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


@pytest.mark.parametrize("url,content_type,body", [
    ("https://cdn.example/video.mp4", "application/vnd.apple.mpegurl", _MP4),
    ("https://cdn.example/video.mp4", "video/mp4; m3u8", _MP4),
    ("https://cdn.example/video.mp4", "application/xml", _MP4),
    ("https://cdn.example/live.m3u8", "application/dash+xml", b"#EXTM3U\n#EXTINF:2,\nseg.ts\n"),
])
def test_posts_validator_rejects_manifest_or_xml_content_type(
    monkeypatch, url, content_type, body,
):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=body, content_type=content_type),
    )
    conn = SimpleNamespace(session=session, headers={})
    assert asyncio.run(posts._validate_media_manifest(conn, url)) is False


@pytest.mark.parametrize("url,content_type,body", [
    ("https://cdn.example/live.m3u8", "application/vnd.apple.mpegurl",
     b"#EXTM3U\n#EXTINF:2,\nseg.ts\n"),
    ("https://cdn.example/video.mp4", "video/mp4", _MP4),
])
def test_posts_validator_accepts_legit_hls_and_mp4(monkeypatch, url, content_type, body):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=body, content_type=content_type),
    )
    conn = SimpleNamespace(session=session, headers={})
    assert asyncio.run(posts._validate_media_manifest(conn, url)) is True


def test_posts_validator_rejects_extensionless_mpd_body(monkeypatch):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=_MPD_UTF8, content_type="text/plain"),
    )
    conn = SimpleNamespace(session=session, headers={})
    assert asyncio.run(posts._validate_media_manifest(
        conn, "https://cdn.example/media/12345")) is False
    assert session.calls == ["https://cdn.example/media/12345"]


def test_resp_test_double_simulates_charset():
    body = "<MPD></MPD>".encode("utf-16")
    resp = _Resp(200, body=body, content_type="text/plain; charset=utf-16")
    assert asyncio.run(resp.text()) == "<MPD></MPD>"
    assert asyncio.run(resp.read()) == body


def test_amateurtv_fetch_text_ignores_misleading_charset(monkeypatch):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {},
        lambda _url: _Resp(
            200, body=b"#EXTM3U\n#EXTINF:2,\nseg.ts\n",
            content_type="application/vnd.apple.mpegurl; charset=utf-16",
        ),
    )
    platform = AmateurTVPlatform(session, {})
    platform.api_min_interval = 0
    assert asyncio.run(platform._fetch_text("https://cdn.example/live.m3u8")).startswith("#EXTM3U")


def test_amateurtv_probe_rejects_mpd_with_misleading_charset(monkeypatch):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {},
        lambda _url: _Resp(
            200, body=_MPD_UTF8, content_type="text/plain; charset=utf-16",
        ),
    )
    platform = AmateurTVPlatform(session, {})
    platform.api_min_interval = 0
    assert asyncio.run(platform._probe_encrypted("https://cdn.example/live.m3u8")) is None


@pytest.mark.parametrize("url", [
    "https://cdn.example/video.mp4",
    "https://cdn.example/video.m4v",
    "https://cdn.example/video.mov",
    "https://cdn.example/video.MP4?token=1",
])
def test_posts_direct_video_downloads_without_ffmpeg(monkeypatch, tmp_path, url):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "safe_remote_url", fake_safe)
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=_MP4, content_type="video/mp4"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    target = tmp_path / "v.mp4"
    ok = asyncio.run(posts._download_video(
        conn, url, target, "ffmpeg", "",
    ))
    assert ok is True
    assert target.exists()
    assert session.calls == [url]
    assert ffmpeg_calls == []


def test_posts_direct_video_fallback_rejects_mpd_body_before_ffmpeg(monkeypatch, tmp_path):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "safe_remote_url", fake_safe)
    body = (
        b'<MPD><Period><AdaptationSet><Representation>'
        b'<BaseURL>http://127.0.0.1/</BaseURL>'
        b'</Representation></AdaptationSet></Period></MPD>'
    )
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=body, content_type="video/mp4"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/video.mp4", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


def test_posts_legit_hls_allowed(monkeypatch, tmp_path):
    import re
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    playlist = (
        b"#EXTM3U\n"
        b'#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n'
        b"#EXTINF:2,\nseg.ts\n"
    )
    session = _FollowingSession(
        {}, lambda _url: _Resp(200, body=playlist, content_type="application/vnd.apple.mpegurl"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_inputs = []
    captured_text = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        ffmpeg_inputs.append(source)
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                captured_text["text"] = resp.read().decode("utf-8")
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    # ffmpeg recibe la lista validada en loopback, no vuelve a pedir la URL al servidor.
    assert len(ffmpeg_inputs) == 1
    assert ffmpeg_inputs[0] != "https://cdn.example/live.m3u8"
    assert ffmpeg_inputs[0].startswith("http://127.0.0.1:")
    assert "cdn.example" not in ffmpeg_inputs[0]
    assert "seg.ts" not in captured_text["text"].splitlines()
    # W-02: ffmpeg solo recibe URI al proxy loopback; las remotas se descargan en Python.
    assert "cdn.example" not in captured_text["text"]
    media_urls = re.findall(
        r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", captured_text["text"],
    )
    assert len(media_urls) == 2
    assert 'URI="' in captured_text["text"]


def test_posts_hls_toctou_hls_then_mpd_ffmpeg_only_reads_validated_local_file(monkeypatch, tmp_path):
    import re
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    hls = (
        b"#EXTM3U\n"
        b'#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n'
        b"#EXTINF:2,\nseg.ts\n"
    )
    calls = []

    def handler(url):
        calls.append(url)
        if len(calls) == 1:
            return _Resp(200, body=hls, content_type="application/vnd.apple.mpegurl")
        return _Resp(200, body=_MPD_UTF8, content_type="application/dash+xml")

    session = _FollowingSession({}, handler)
    conn = SimpleNamespace(session=session, headers={})
    seen = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        seen["input"] = source
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                seen["text"] = resp.read().decode("utf-8")
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    assert calls == ["https://cdn.example/live.m3u8"]
    assert seen["input"] != "https://cdn.example/live.m3u8"
    assert seen["input"].startswith("http://127.0.0.1:")
    assert "cdn.example" not in seen["text"]
    assert len(re.findall(r"/media/\d+", seen["text"])) == 2
    assert "<MPD" not in seen["text"]


def test_amateurtv_record_hls_toctou_hls_then_mpd_ffmpeg_reads_local_playlist(monkeypatch, tmp_path):
    import re
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    hls = (
        b"#EXTM3U\n"
        b'#EXT-X-KEY:METHOD=SAMPLE-AES,URI="key.bin"\n'
        b"#EXTINF:2,\nseg.m4s\n"
    )
    calls = []

    def handler(url):
        calls.append(url)
        if len(calls) == 1:
            return _Resp(200, body=hls, content_type="application/vnd.apple.mpegurl")
        return _Resp(200, body=_MPD_UTF8, content_type="application/dash+xml")

    session = _FollowingSession({}, handler)
    platform = AmateurTVPlatform(session, {"ffmpeg_path": "ffmpeg"})
    platform.api_min_interval = 0
    spawned = []
    seen = {}

    class _FakeProc:
        returncode = 0

        def terminate(self):
            pass

        async def wait(self):
            return 0

        def kill(self):
            pass

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        seen["env"] = kwargs.get("env") or {}
        source = args[args.index("-i") + 1]
        seen["input"] = source
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                seen["text"] = resp.read().decode("utf-8")
        return _FakeProc()

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(platform._record_hls("https://cdn.example/live.m3u8", tmp_path, None))
    assert calls == ["https://cdn.example/live.m3u8"]
    assert len(spawned) == 1
    assert seen["input"] != "https://cdn.example/live.m3u8"
    assert seen["input"].startswith("http://127.0.0.1:")
    assert "cdn.example" not in seen["text"]
    assert len(re.findall(r"/media/\d+", seen["text"])) == 2
    assert 'URI="' in seen["text"]
    assert "127.0.0.1" in seen["env"].get("no_proxy", "")
    args = spawned[0]
    whitelist = args[args.index("-protocol_whitelist") + 1].split(",")
    assert set(whitelist) == {"http", "https", "tcp", "tls", "crypto"}
    assert args[args.index("-max_redirects") + 1] == "0"


def test_run_ffmpeg_hls_uses_strict_whitelist_and_zero_redirects(monkeypatch, tmp_path):
    from core import posts

    captured = {}

    class _Result:
        returncode = 1

    def fake_run(cmd, capture_output=True, timeout=0, env=None):
        captured["cmd"] = list(cmd)
        captured["env"] = env or {}
        return _Result()

    monkeypatch.setattr(posts.subprocess, "run", fake_run)
    posts._run_ffmpeg_hls(
        "ffmpeg", "http://127.0.0.1:1234/playlist.m3u8", tmp_path / "v.mp4",
        "https://ref.example/",
    )
    cmd = captured["cmd"]
    whitelist = cmd[cmd.index("-protocol_whitelist") + 1].split(",")
    assert set(whitelist) == {"http", "https", "tcp", "tls", "crypto"}
    assert cmd[cmd.index("-max_redirects") + 1] == "0"
    assert cmd[cmd.index("-i") + 1] == "http://127.0.0.1:1234/playlist.m3u8"
    assert "127.0.0.1" in captured["env"].get("no_proxy", "")


def test_loopback_bypass_proxy_env_preserves_existing_hosts(monkeypatch):
    from core import url_safety

    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    env = url_safety.loopback_bypass_proxy_env({"NO_PROXY": "example.com,.internal"})
    hosts = env["no_proxy"].split(",")
    assert "example.com" in hosts and ".internal" in hosts
    assert {"127.0.0.1", "localhost", "::1"} <= set(hosts)


def test_posts_hls_video_rejects_private_segment_before_ffmpeg(monkeypatch, tmp_path):
    from core import posts

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    playlist = b"#EXTM3U\n#EXTINF:2,\nhttp://127.0.0.1/seg.ts\n"
    session = _FollowingSession(
        {},
        lambda _url: _Resp(200, body=playlist, content_type="application/vnd.apple.mpegurl"),
    )
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []

    def fake_ffmpeg(*args, **kwargs):
        ffmpeg_calls.append(args)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []


@pytest.mark.parametrize("text", [
    (
        '<MPD><Period><AdaptationSet><Representation>'
        '<BaseURL>http://127.0.0.1/</BaseURL>'
        '</Representation></AdaptationSet></Period></MPD>'
    ),
    (
        '<!-- #EXTM3U --><MPD><Period><AdaptationSet><Representation>'
        '<BaseURL>http://127.0.0.1/</BaseURL>'
        '</Representation></AdaptationSet></Period></MPD>'
    ),
    "<html><body>error</body></html>",
])
def test_amateurtv_record_hls_rejects_non_hls_or_mpd_before_ffmpeg(monkeypatch, tmp_path, text):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    platform = AmateurTVPlatform(None, {"ffmpeg_path": "ffmpeg"})

    async def fake_fetch(_url: str) -> str:
        return text

    monkeypatch.setattr(platform, "_fetch_text", fake_fetch)
    spawned = []

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        raise AssertionError("ffmpeg no debería arrancar con un cuerpo que no es HLS")

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(platform._record_hls("https://cdn.example/live.m3u8", tmp_path, None))
    assert spawned == []


def test_amateurtv_probe_rejects_mpd_body():
    from platforms.amateurtv import AmateurTVPlatform

    platform = AmateurTVPlatform(None, {})
    body = (
        '<!-- #EXTM3U --><MPD><Period><AdaptationSet><Representation>'
        '<BaseURL>http://127.0.0.1/</BaseURL>'
        '</Representation></AdaptationSet></Period></MPD>'
    )

    async def fake_fetch(_url: str) -> str:
        return body

    platform._fetch_text = fake_fetch
    assert asyncio.run(platform._probe_encrypted("https://cdn.example/live.m3u8")) is None


def test_hls_playlist_helper_accepts_only_valid_hls_at_start():
    from core import url_safety

    assert url_safety.is_hls_playlist("#EXTM3U\n#EXTINF:2,\nseg.ts\n")
    assert url_safety.is_hls_playlist("\ufeff \t\r\n#EXTM3U\n")
    assert not url_safety.is_hls_playlist(None)
    assert not url_safety.is_hls_playlist("")
    assert not url_safety.is_hls_playlist("<html>#EXTM3U</html>")
    assert not url_safety.is_hls_playlist(
        "<!-- comment -->#EXTM3U\n#EXTINF:2,\nseg.ts\n")
    assert not url_safety.is_hls_playlist(
        "garbage\n#EXTM3U\n#EXTINF:2,\nseg.ts\n")
    assert not url_safety.is_hls_playlist(
        "#EXTM3U\n<MPD><Period></Period></MPD>")
    assert not url_safety.is_hls_playlist(
        "#EXTM3U\n#EXT-X-STREAM-INF:PROFILES=dash:profile\nv.m3u8\n")


def test_hls_playlist_helper_shared_across_api_posts_and_amateurtv():
    import api
    import platforms.amateurtv as amateurtv_module
    from core import url_safety

    assert amateurtv_module.is_hls_playlist is url_safety.is_hls_playlist
    assert api._is_hls_playlist("#EXTM3U\n<MPD></MPD>") is False
    assert api._is_hls_playlist("<!-- #EXTM3U --><MPD></MPD>") is False
    assert api._is_hls_playlist("#EXTM3U\n#EXTINF:2,\nseg.ts\n") is True


@pytest.mark.parametrize("body", [
    "garbage\n#EXTM3U\n#EXTINF:2,\nseg.ts\n",
    "<!-- #EXTM3U -->\n#EXTINF:2,\nseg.ts\n",
    "#EXTM3U\n<MPD><Period></Period></MPD>",
])
def test_amateurtv_record_hls_rejects_invalid_hls_body(monkeypatch, tmp_path, body):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    platform = AmateurTVPlatform(None, {"ffmpeg_path": "ffmpeg"})

    async def fake_fetch(_url: str) -> str:
        return body

    monkeypatch.setattr(platform, "_fetch_text", fake_fetch)
    spawned = []

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        raise AssertionError("ffmpeg no debería arrancar con un cuerpo que no es HLS válido")

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(platform._record_hls("https://cdn.example/live.m3u8", tmp_path, None))
    assert spawned == []


@pytest.mark.parametrize("variant_body", [
    "garbage\n#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"k\"\n#EXTINF:2,\nseg.ts\n",
    "<!-- #EXTM3U --><MPD><Period></Period></MPD>",
    "<html><body>error</body></html>",
])
def test_amateurtv_probe_rejects_non_hls_variant_subplaylist(variant_body):
    from platforms.amateurtv import AmateurTVPlatform

    master = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow.m3u8\n"
    bodies = {
        "https://cdn.example/live.m3u8": master,
        "https://cdn.example/low.m3u8": variant_body,
    }

    async def fake_fetch(url: str) -> str:
        return bodies[url]

    platform = AmateurTVPlatform(None, {})
    platform._fetch_text = fake_fetch
    assert asyncio.run(platform._probe_encrypted("https://cdn.example/live.m3u8")) is None


def test_diagnostics_redacts_path_lists(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    import os
    import api
    import web_panel as wp
    from core.session_manager import SessionManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    cfg = ConfigManager(tmp_path / "config.yaml")
    home = Path.home()
    old_home = str(home / "old-temp")
    other = "D:\\outside\\other-temp" if os.name == "nt" else "/opt/other-temp"
    cfg.data["paths"]["previous_temp_dirs"] = [old_home, other]
    cfg.save()
    mgr = SessionManager(asyncio.Queue())
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}

    async def run():
        app = wp.create_web_app(cfg, mgr, asyncio.Queue())
        async with TestClient(TestServer(app)) as client:
            async with client.get("/api/diagnostics", headers=headers) as resp:
                assert resp.status == 200
                return await resp.json()

    data = asyncio.run(run())
    assert data["paths"]["previous_temp_dirs"] == [
        "~" + os.sep + "old-temp", other
    ]
    # Nested lists/dicts are redacted too if another list of paths appears later.
    assert api._redact_diag_path_value([old_home, [other]]) == [
        "~" + os.sep + "old-temp", [other]
    ]


def test_diagnostics_no_bloquea_el_bucle_el_reload_y_sqlite(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    import time
    import web_panel as wp
    from core import models_store
    from core.session_manager import SessionManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    cfg = ConfigManager(tmp_path / "config.yaml")
    mgr = SessionManager(asyncio.Queue())
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}
    monkeypatch.setattr(models_store, "_store", None)
    ticks = {"n": 0}
    during = {}
    original_reload = ConfigManager.reload
    original_store_reload = ModelsStore.reload_if_changed

    def slow_reload(self):
        before = ticks["n"]
        time.sleep(0.15)
        during["config"] = ticks["n"] - before
        return original_reload(self)

    def slow_store_reload(self):
        before = ticks["n"]
        time.sleep(0.15)
        during["models"] = ticks["n"] - before
        return original_store_reload(self)

    monkeypatch.setattr(ConfigManager, "reload", slow_reload)
    monkeypatch.setattr(ModelsStore, "reload_if_changed", slow_store_reload)

    async def run():
        app = wp.create_web_app(cfg, mgr, asyncio.Queue())
        running = True

        async def ticker():
            while running:
                ticks["n"] += 1
                await asyncio.sleep(0.01)

        task = asyncio.create_task(ticker())
        try:
            async with TestClient(TestServer(app)) as client:
                async with client.get("/api/diagnostics", headers=headers) as resp:
                    assert resp.status == 200
                    await resp.json()
        finally:
            running = False
            await task

    asyncio.run(run())
    assert during.get("config", -1) >= 2
    assert during.get("models", -1) >= 2


@pytest.mark.parametrize(("route", "path_fn"), [
    ("/library/thumb?p=x.mp4", "thumb_path"),
    ("/library/preview?p=x.mp4", "preview_path"),
])
def test_library_cache_stat_no_bloquea_el_bucle(tmp_path, monkeypatch, route, path_fn):
    from aiohttp.test_utils import TestClient, TestServer
    import time
    import web_panel as wp
    from core import library
    from core.session_manager import SessionManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    cfg = ConfigManager(tmp_path / "config.yaml")
    mgr = SessionManager(asyncio.Queue())
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}
    ticks = {"n": 0}
    waited = []

    class SlowFile:
        def exists(self):
            before = ticks["n"]
            time.sleep(0.12)
            waited.append(ticks["n"] - before)
            return True

        def stat(self):
            before = ticks["n"]
            time.sleep(0.12)
            waited.append(ticks["n"] - before)
            return SimpleNamespace(st_size=4)

        def read_bytes(self):
            return b"jpeg"

    monkeypatch.setattr(library, "resolve_library_video", lambda out, rel: object())
    monkeypatch.setattr(library, path_fn, lambda v, d: SlowFile())

    async def run():
        app = wp.create_web_app(cfg, mgr, asyncio.Queue())
        running = True

        async def ticker():
            while running:
                ticks["n"] += 1
                await asyncio.sleep(0.01)

        task = asyncio.create_task(ticker())
        try:
            async with TestClient(TestServer(app)) as client:
                async with client.get(route, headers=headers) as resp:
                    assert resp.status == 200
                    assert await resp.read() == b"jpeg"
        finally:
            running = False
            await task

    asyncio.run(run())
    assert waited
    assert min(waited) >= 2


# --- R-02: fetchers de API/páginas validan cada redirección ---


def _patch_public_safe(monkeypatch, module):
    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(module, "safe_remote_url", fake_safe)


def _patch_no_throttle_wait(monkeypatch, module):
    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(module._HostThrottle, "wait", classmethod(no_wait))


def test_api_get_json_blocks_redirect_to_private(monkeypatch):
    import platforms.base as base_module
    from core.url_safety import UnsafeRemoteUrl
    from platforms.chaturbate import ChaturbatePlatform

    _patch_public_safe(monkeypatch, base_module)
    session = _FollowingSession(
        {"https://api.example/x/": "http://127.0.0.1/secret"},
        lambda _url: _Resp(200, body=b'{"room_status":"public"}',
                           content_type="application/json"),
    )
    plat = ChaturbatePlatform(session, {})
    plat.api_min_interval = 0
    with pytest.raises(UnsafeRemoteUrl):
        asyncio.run(plat._api_get_json("https://api.example/x/"))
    assert session.calls == ["https://api.example/x/"]


def test_api_get_json_follows_public_redirect(monkeypatch):
    import platforms.base as base_module
    from platforms.chaturbate import ChaturbatePlatform

    _patch_public_safe(monkeypatch, base_module)
    session = _FollowingSession(
        {"https://api.example/x/": "https://8.8.8.8/x/"},
        lambda url: _Resp(200, body=b'{"room_status":"public"}',
                          content_type="application/json") if "8.8.8.8" in url
        else _Resp(404),
    )
    plat = ChaturbatePlatform(session, {})
    plat.api_min_interval = 0
    assert asyncio.run(plat._api_get_json("https://api.example/x/")) == (
        200, {"room_status": "public"})
    assert session.calls == ["https://api.example/x/", "https://8.8.8.8/x/"]


def test_posts_json_get_blocks_redirect_to_private(monkeypatch):
    from core import posts
    from core.url_safety import UnsafeRemoteUrl

    _patch_public_safe(monkeypatch, posts)
    session = _FollowingSession(
        {"https://api.example/api/x": "http://127.0.0.1/secret"},
        lambda _url: _Resp(200, body=b'{"ok":true}', content_type="application/json"),
    )
    conn = SimpleNamespace(session=session, headers={})
    with pytest.raises(UnsafeRemoteUrl):
        asyncio.run(posts._json_get(conn, "https://api.example/api/x", {}))
    assert session.calls == ["https://api.example/api/x"]


def test_posts_stripchat_blocked_redirect_reports_security_error(monkeypatch):
    from core import posts

    _patch_public_safe(monkeypatch, posts)
    _patch_no_throttle_wait(monkeypatch, posts)
    session = _FollowingSession(
        {"https://es.stripchat.com/api/front/users/user-ids/Modelo": "http://127.0.0.1/secret"},
        lambda _url: _Resp(200, body=b'{"id":7}', content_type="application/json"),
    )
    conn = SimpleNamespace(session=session, headers={})
    res = asyncio.run(posts._fetch_stripchat(conn, "Modelo"))
    assert res["ok"] is False
    assert res.get("security_blocked") is True
    assert "no encontró a esa modelo" not in res["msg"]
    assert "seguridad" in res["msg"].lower()
    assert session.calls == ["https://es.stripchat.com/api/front/users/user-ids/Modelo"]


def test_posts_json_get_follows_public_redirect(monkeypatch):
    from core import posts

    _patch_public_safe(monkeypatch, posts)
    session = _FollowingSession(
        {"https://api.example/api/x": "https://8.8.8.8/api/x"},
        lambda url: _Resp(200, body=b'{"ok":true}',
                          content_type="application/json") if "8.8.8.8" in url
        else _Resp(404),
    )
    conn = SimpleNamespace(session=session, headers={})
    assert asyncio.run(posts._json_get(conn, "https://api.example/api/x", {})) == {"ok": True}
    assert session.calls == ["https://api.example/api/x", "https://8.8.8.8/api/x"]


def test_amateurtv_fetch_text_follows_public_redirect(monkeypatch):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    _patch_public_safe(monkeypatch, amateurtv_module)
    browser_calls = []

    async def no_browser(*args, **kwargs):
        browser_calls.append(1)
        return None

    session = _FollowingSession(
        {"https://cdn.example/live.m3u8": "https://8.8.8.8/live.m3u8"},
        lambda url: _Resp(200, body=b"#EXTM3U\n",
                          content_type="application/vnd.apple.mpegurl") if "8.8.8.8" in url
        else _Resp(404),
    )
    platform = AmateurTVPlatform(session, {})
    platform.api_min_interval = 0
    monkeypatch.setattr(platform, "_browser_fetch", no_browser)
    assert asyncio.run(platform._fetch_text("https://cdn.example/live.m3u8")) == "#EXTM3U\n"
    assert session.calls == ["https://cdn.example/live.m3u8", "https://8.8.8.8/live.m3u8"]
    assert browser_calls == []


def test_amateurtv_get_json_blocks_redirect_to_private(monkeypatch):
    import platforms.amateurtv as amateurtv_module
    from core.url_safety import UnsafeRemoteUrl
    from platforms.amateurtv import AmateurTVPlatform

    _patch_public_safe(monkeypatch, amateurtv_module)
    browser_calls = []

    async def no_browser(*args, **kwargs):
        browser_calls.append(1)
        return None

    session = _FollowingSession(
        {"https://api.example/show/Modelo": "http://169.254.169.254/latest"},
        lambda _url: _Resp(200, body=b'{"status":"online"}', content_type="application/json"),
    )
    platform = AmateurTVPlatform(session, {})
    platform.api_min_interval = 0
    monkeypatch.setattr(platform, "_browser_fetch", no_browser)
    status, data, error = asyncio.run(platform._get_json("https://api.example/show/Modelo", {}))
    assert (status, data) == (None, None)
    assert isinstance(error, UnsafeRemoteUrl)
    assert session.calls == ["https://api.example/show/Modelo"]
    assert browser_calls == []


def test_camsoda_blocks_redirect_to_private(monkeypatch):
    import platforms.camsoda as camsoda_module
    from platforms.base import TransientPlatformError
    from platforms.camsoda import CamSodaPlatform

    _patch_public_safe(monkeypatch, camsoda_module)
    _patch_no_throttle_wait(monkeypatch, camsoda_module)

    class _Browser:
        def __init__(self):
            self.calls = []

        async def get(self, url, **kwargs):
            self.calls.append(url)
            if url == "https://www.camsoda.com/es/Modelo":
                return SimpleNamespace(
                    status_code=302,
                    headers={"Location": "http://127.0.0.1/secret"},
                    content=b"",
                )
            raise AssertionError(f"no debe pedir la URL privada: {url}")

    session = _FollowingSession(
        {},
        lambda _url: _Resp(200, body=b'{"status":"public"}', content_type="application/json"),
    )
    browser = _Browser()
    plat = CamSodaPlatform(session, {})
    plat._browser_session = browser
    with pytest.raises(TransientPlatformError):
        asyncio.run(plat.get_stream_url("Modelo"))
    assert browser.calls == ["https://www.camsoda.com/es/Modelo"]
    assert session.calls == []


class _NoStateBrowser:
    """Navegador que devuelve una página de CamSoda sin __PRELOADED_STATE__ (fallback legacy)."""

    def __init__(self):
        self.calls = []

    async def get(self, url, **kwargs):
        self.calls.append(url)
        return SimpleNamespace(
            status_code=200,
            headers={},
            content=b"<html><body>sin estado</body></html>",
        )


@pytest.mark.parametrize("target", [
    "http://127.0.0.1/secret",
    "http://169.254.169.254/latest/meta-data/",
])
def test_camsoda_fallback_legacy_blocks_redirect_to_private(monkeypatch, target):
    import platforms.camsoda as camsoda_module
    from platforms.base import TransientPlatformError
    from platforms.camsoda import CamSodaPlatform

    _patch_public_safe(monkeypatch, camsoda_module)
    _patch_no_throttle_wait(monkeypatch, camsoda_module)
    api = "https://www.camsoda.com/api/v1/video/rtmp/Modelo"
    session = _FollowingSession(
        {api: target},
        lambda _url: _Resp(200, body=b'{"status":"public"}', content_type="application/json"),
    )
    plat = CamSodaPlatform(session, {})
    browser = _NoStateBrowser()
    plat._browser_session = browser
    with pytest.raises(TransientPlatformError):
        asyncio.run(plat.get_stream_url("Modelo"))
    assert session.calls == [api]
    assert browser.calls == ["https://www.camsoda.com/es/Modelo"]


def test_stripchat_blocks_redirect_to_private(monkeypatch):
    import platforms.stripchat as stripchat_module
    from platforms.base import TransientPlatformError
    from platforms.stripchat import StripchatPlatform

    _patch_public_safe(monkeypatch, stripchat_module)
    _patch_no_throttle_wait(monkeypatch, stripchat_module)
    session = _FollowingSession(
        {"https://es.stripchat.com/Modelo": "http://127.0.0.1/secret"},
        lambda _url: _Resp(200, body=b"<html></html>", content_type="text/html"),
    )
    plat = StripchatPlatform(session, {})
    with pytest.raises(TransientPlatformError):
        asyncio.run(plat.get_stream_url("Modelo"))
    assert session.calls == ["https://es.stripchat.com/Modelo"]


def test_profiles_stripchat_blocks_redirect_to_private(monkeypatch):
    from core import profiles
    from core.url_safety import UnsafeRemoteUrl
    from platforms.base import _HostThrottle

    _patch_public_safe(monkeypatch, profiles)

    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(_HostThrottle, "wait", classmethod(no_wait))
    session = _FollowingSession(
        {"https://es.stripchat.com/Modelo": "http://127.0.0.1/secret"},
        lambda _url: _Resp(200, body=b"<html></html>", content_type="text/html"),
    )
    conn = SimpleNamespace(session=session, headers={})
    with pytest.raises(UnsafeRemoteUrl):
        asyncio.run(profiles._stripchat(conn, "Modelo"))
    assert session.calls == ["https://es.stripchat.com/Modelo"]


def test_profiles_amateur_blocks_redirect_to_private(monkeypatch):
    from core import profiles

    _patch_public_safe(monkeypatch, profiles)
    page = "https://www.amateur.tv/Modelo"
    api = "https://www.amateur.tv/v3/readmodel/show/Modelo/es"
    cache = "https://www.amateur.tv/v3/readmodel/cache/show/Modelo/es"
    session = _FollowingSession(
        {
            page: "http://127.0.0.1/p",
            api: "http://169.254.169.254/a",
            cache: "http://192.168.1.10/c",
        },
        lambda _url: _Resp(200, body=b'{"status":"online"}', content_type="application/json"),
    )
    conn = SimpleNamespace(session=session, headers={})
    res = asyncio.run(profiles._amateur(conn, "Modelo"))
    assert res["ok"] is False
    assert set(session.calls) == {page, api, cache}


def test_profiles_chaturbate_blocks_redirect_to_private(monkeypatch):
    from core import profiles
    from platforms.base import _HostThrottle

    _patch_public_safe(monkeypatch, profiles)
    monkeypatch.setattr(profiles, "avatar_file", lambda platform, user: None)

    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(_HostThrottle, "wait", classmethod(no_wait))
    page = "https://chaturbate.com/Modelo/"
    session = _FollowingSession(
        {page: "http://127.0.0.1/secret"},
        lambda _url: _Resp(200, body=b"<html></html>", content_type="text/html"),
    )

    async def fake_api(url):
        return 200, {"room_status": "public"}

    conn = SimpleNamespace(session=session, headers={}, _api_get_json=fake_api)
    res = asyncio.run(profiles._chaturbate(conn, "Modelo"))
    assert res["ok"] is True
    assert session.calls == [page]


# --- Q-03: el remux del visor valida la lista antes de ffmpeg y restringe protocolos ---


def _run_remux_viewer(tmp_path, monkeypatch, body: bytes, content_type: str):
    import api
    import web_panel as wp
    from aiohttp.test_utils import TestClient, TestServer
    from core.session_manager import SessionManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    cfg = ConfigManager(tmp_path / "config.yaml")
    cfg.data["paths"]["temp_dir"] = str(tmp_path / "temp")
    cfg.data["paths"]["output_dir"] = str(tmp_path / "out")
    cfg.save()
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}
    stream_url = "https://cdn.example/live.m3u8"
    calls: list[str] = []

    class Conn:
        headers = {"User-Agent": "TestUA", "Referer": "https://www.amateur.tv/"}

        async def get_stream_url(self, _user):
            return stream_url

        async def _media_fetch(self, url, headers=None, timeout=20, lane="recording"):
            calls.append(url)
            if isinstance(body, dict):
                entry = body.get(url)
                if entry is None:
                    return 404, "text/plain", b""
                if isinstance(entry, tuple):
                    payload, ctype = entry
                else:
                    payload, ctype = entry, content_type
                if isinstance(payload, str):
                    payload = payload.encode("utf-8")
                return 200, ctype, payload
            return 200, content_type, body

    conn = Conn()
    session_name = "Modelo-AmateurTV-2026-12-31T02_00_00+01_00"
    session_dir = tmp_path / session_name
    session_dir.mkdir()
    key = "amateurtv::Modelo"
    mgr = SessionManager(asyncio.Queue())
    mgr.live_urls[key] = (stream_url, {}, conn)
    mgr.session_dirs[key] = session_dir

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(api, "_safe_remote_url", fake_safe)
    spawned = []
    seen = {}

    class FakeProc:
        returncode = None

        def terminate(self):
            self.returncode = 0

        async def wait(self):
            return 0

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        seen["env"] = kwargs.get("env") or {}
        source = args[args.index("-i") + 1]
        seen["input"] = source
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                seen["text"] = resp.read().decode("utf-8")
        Path(args[-1]).write_text("#EXTM3U\n#EXTINF:2,\nseg.ts\n", encoding="utf-8")
        return FakeProc()

    monkeypatch.setattr(api.asyncio, "create_subprocess_exec", fake_exec)

    async def run():
        app = wp.create_web_app(cfg, mgr, asyncio.Queue())
        async with TestClient(TestServer(app)) as client:
            async with client.get(
                "/api/live", params={"name": session_name}, headers=headers,
            ) as resp:
                data = await resp.json()
            assert data.get("ok") is True
            async with client.get(urlsplit(data["url"]).path, headers=headers) as resp:
                status = resp.status
                text = await resp.text()
            async with client.post("/api/shutdown", headers=headers):
                pass
            return status, text

    status, text = asyncio.run(run())
    return status, text, spawned, seen, calls


@pytest.mark.parametrize(("body", "content_type"), [
    (
        _MPD_UTF8,
        "text/plain",
    ),
    (
        b"#EXTM3U\n#EXTINF:2,\nhttp://127.0.0.1/seg.ts\n",
        "application/vnd.apple.mpegurl",
    ),
])
def test_remux_viewer_rejects_mpd_or_private_url_before_ffmpeg(
    tmp_path, monkeypatch, body, content_type,
):
    status, _, spawned, seen, calls = _run_remux_viewer(
        tmp_path, monkeypatch, body, content_type,
    )
    assert status == 503
    assert spawned == []
    assert calls == ["https://cdn.example/live.m3u8"]
    assert "input" not in seen


def test_remux_viewer_launches_ffmpeg_with_whitelist_and_validated_local_playlist(
    tmp_path, monkeypatch,
):
    import re

    status, _, spawned, seen, calls = _run_remux_viewer(
        tmp_path,
        monkeypatch,
        b"#EXTM3U\n#EXTINF:2,\nseg.ts\n",
        "application/vnd.apple.mpegurl",
    )
    assert status == 200
    assert calls == ["https://cdn.example/live.m3u8"]
    assert len(spawned) == 1
    args = spawned[0]
    assert seen["input"] != "https://cdn.example/live.m3u8"
    assert seen["input"].startswith("http://127.0.0.1:")
    assert "cdn.example" not in seen["text"]
    assert re.search(
        r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", seen["text"],
    )
    whitelist = args[args.index("-protocol_whitelist") + 1].split(",")
    assert set(whitelist) == {"http", "https", "tcp", "tls", "crypto"}
    assert args[args.index("-max_redirects") + 1] == "0"
    assert "127.0.0.1" in seen["env"].get("no_proxy", "")


# --- W-01: validar también las playlists hijas de una lista maestra HLS ---


def _hls_session(bodies: dict):
    def handler(url: str):
        entry = bodies.get(url)
        if entry is None:
            return _Resp(404, body=b"", content_type="text/plain")
        if isinstance(entry, tuple):
            text, ctype = entry
        else:
            text, ctype = entry, "application/vnd.apple.mpegurl"
        return _Resp(200, body=text.encode("utf-8"), content_type=ctype)

    return _FollowingSession({}, handler)


def _master_body(variant_uri: str = "variant.m3u8", audio_uri: str | None = None) -> str:
    lines = ["#EXTM3U"]
    if audio_uri is not None:
        lines.append(
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Audio",DEFAULT=YES,'
            f'URI="{audio_uri}"'
        )
        lines.append('#EXT-X-STREAM-INF:BANDWIDTH=900000,AUDIO="aud"')
    else:
        lines.append("#EXT-X-STREAM-INF:BANDWIDTH=900000")
    lines.append(variant_uri)
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize("private_segment", [
    "http://127.0.0.1/seg.ts",
    "http://127.0.0.3/seg.ts",
])
def test_posts_hls_master_rejects_nested_private_variant_before_ffmpeg(
    monkeypatch, tmp_path, private_segment,
):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": _master_body(),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n"
            f"{private_segment}\n"
        ),
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


@pytest.mark.parametrize("variant_uri", [
    "http://127.0.0.1/variant.m3u8",
    "http://127.0.0.3/variant.m3u8",
])
def test_posts_hls_master_rejects_private_variant_uri_before_ffmpeg(
    monkeypatch, tmp_path, variant_uri,
):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {"https://cdn.example/master.m3u8": _master_body(variant_uri)}
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert session.calls == ["https://cdn.example/master.m3u8"]


def test_posts_hls_master_with_public_variants_downloads(monkeypatch, tmp_path):
    import re
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": (
            "#EXTM3U\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=300000,RESOLUTION=640x360\n"
            "low.m3u8\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=1280x720\n"
            "high.m3u8\n"
        ),
        "https://cdn.example/low.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-low.ts\n"
        ),
        "https://cdn.example/high.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-high.ts\n"
        ),
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_inputs = []
    captured = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        ffmpeg_inputs.append(source)
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                captured["text"] = resp.read().decode("utf-8")
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    assert len(ffmpeg_inputs) == 1
    assert ffmpeg_inputs[0].startswith("http://127.0.0.1:")
    text = captured["text"]
    assert "#EXT-X-STREAM-INF" not in text
    assert "cdn.example" not in text
    assert len(re.findall(r"/media/\d+", text)) == 1
    assert "seg-high.ts" not in text
    # Solo se descarga la variante elegida (la primera), no todas en serie.
    assert session.calls == [
        "https://cdn.example/master.m3u8",
        "https://cdn.example/low.m3u8",
    ]


def test_posts_hls_master_accepts_missing_non_chosen_audio(monkeypatch, tmp_path):
    import re
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": (
            "#EXTM3U\n"
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="English",DEFAULT=YES,'
            'URI="audio-en.m3u8"\n'
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Spanish",DEFAULT=NO,'
            'URI="audio-es.m3u8"\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=900000,AUDIO="aud"\n'
            "variant.m3u8\n"
        ),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-v.ts\n"
        ),
        "https://cdn.example/audio-en.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-a.ts\n"
        ),
        # audio-es.m3u8 no existe (404): no es el elegido y no debe tumbar la maestra.
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_inputs = []
    served = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        ffmpeg_inputs.append(source)
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                top = resp.read().decode("utf-8")
            served["top"] = top
            for link in re.findall(
                r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+\.m3u8", top,
            ):
                with urlopen(link, timeout=5) as resp:
                    served[link.rsplit("/", 1)[-1]] = resp.read().decode("utf-8")
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    assert len(ffmpeg_inputs) == 1
    assert session.calls == [
        "https://cdn.example/master.m3u8",
        "https://cdn.example/variant.m3u8",
        "https://cdn.example/audio-en.m3u8",
    ]
    assert "audio.m3u8" in served
    assert "#EXTM3U" in served["audio.m3u8"]
    assert "/media/" in served["audio.m3u8"]
    assert "cdn.example" not in served["audio.m3u8"]


def test_posts_hls_master_ignores_missing_non_chosen_variant(monkeypatch, tmp_path):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": (
            "#EXTM3U\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=300000\n"
            "low.m3u8\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=900000\n"
            "high.m3u8\n"
        ),
        "https://cdn.example/low.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-low.ts\n"
        ),
        # high.m3u8 no existe (404): variante no elegida, no debe pedirse.
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_inputs = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", lambda *a, **k: (
        ffmpeg_inputs.append(a[1]) or Path(a[2]).write_bytes(_MP4) or True
    ))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    assert len(ffmpeg_inputs) == 1
    assert session.calls == [
        "https://cdn.example/master.m3u8",
        "https://cdn.example/low.m3u8",
    ]


def test_posts_hls_master_rejects_missing_chosen_variant(monkeypatch, tmp_path):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": (
            "#EXTM3U\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=300000\n"
            "low.m3u8\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=900000\n"
            "high.m3u8\n"
        ),
        # low.m3u8 (la variante elegida) no existe (404): debe rechazarse.
        "https://cdn.example/high.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-high.ts\n"
        ),
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()
    assert session.calls == [
        "https://cdn.example/master.m3u8",
        "https://cdn.example/low.m3u8",
    ]


def test_posts_hls_master_downloads_only_chosen_variant(monkeypatch, tmp_path):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": (
            "#EXTM3U\n" + "".join(
                f"#EXT-X-STREAM-INF:BANDWIDTH={i + 1}\nv{i}.m3u8\n"
                for i in range(10)
            )
        ),
        **{
            f"https://cdn.example/v{i}.m3u8": (
                f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg{i}.ts\n"
            )
            for i in range(10)
        },
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    assert session.calls == [
        "https://cdn.example/master.m3u8",
        "https://cdn.example/v0.m3u8",
    ]


@pytest.mark.parametrize(("audio_uri", "audio_body"), [
    ("http://127.0.0.3/audio.m3u8", None),
    (
        "audio.m3u8",
        "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nhttp://127.0.0.3/seg-a.ts\n",
    ),
])
def test_posts_hls_master_rejects_private_ext_x_media_before_ffmpeg(
    monkeypatch, tmp_path, audio_uri, audio_body,
):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": _master_body(audio_uri=audio_uri),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-v.ts\n"
        ),
    }
    if audio_body is not None:
        bodies["https://cdn.example/audio.m3u8"] = audio_body
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert not (tmp_path / "v.mp4").exists()


def test_posts_hls_master_with_public_ext_x_media_audio_works(monkeypatch, tmp_path):
    import re
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": _master_body(audio_uri="audio.m3u8"),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-v.ts\n"
        ),
        "https://cdn.example/audio.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-a.ts\n"
        ),
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_inputs = []
    served = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        ffmpeg_inputs.append(source)
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                top = resp.read().decode("utf-8")
            served["top"] = top
            for link in re.findall(
                r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+\.m3u8", top,
            ):
                with urlopen(link, timeout=5) as resp:
                    served[link.rsplit("/", 1)[-1]] = resp.read().decode("utf-8")
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    assert len(ffmpeg_inputs) == 1
    assert ffmpeg_inputs[0].startswith("http://127.0.0.1:")
    top = served["top"]
    assert "#EXT-X-MEDIA" in top and "http://127.0.0.1:" in top
    assert "#EXT-X-STREAM-INF" in top
    assert "https://cdn.example" not in top
    assert "cdn.example" not in served["video.m3u8"]
    assert "cdn.example" not in served["audio.m3u8"]
    assert "/media/" in served["video.m3u8"]
    assert "/media/" in served["audio.m3u8"]


def test_amateurtv_record_hls_master_rejects_nested_private_before_ffmpeg(monkeypatch, tmp_path):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": _master_body(),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nhttp://127.0.0.3/seg.ts\n"
        ),
    }
    platform = AmateurTVPlatform(None, {"ffmpeg_path": "ffmpeg"})

    async def fake_fetch(url: str) -> str:
        return bodies[url]

    monkeypatch.setattr(platform, "_fetch_text", fake_fetch)
    spawned = []

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        raise AssertionError("ffmpeg no debería arrancar con una variante privada")

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(platform._record_hls("https://cdn.example/master.m3u8", tmp_path, None))
    assert spawned == []


def test_amateurtv_record_hls_master_with_public_variant_records(monkeypatch, tmp_path):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": _master_body(),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg.m4s\n"
        ),
    }
    platform = AmateurTVPlatform(None, {"ffmpeg_path": "ffmpeg"})

    async def fake_fetch(url: str) -> str:
        return bodies[url]

    monkeypatch.setattr(platform, "_fetch_text", fake_fetch)
    spawned = []
    seen = {}

    class _FakeProc:
        returncode = 0

        def terminate(self):
            pass

        async def wait(self):
            return 0

        def kill(self):
            pass

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        source = args[args.index("-i") + 1]
        seen["input"] = source
        if source.startswith("http://127.0.0.1:"):
            with urlopen(source, timeout=5) as resp:
                seen["text"] = resp.read().decode("utf-8")
        return _FakeProc()

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(platform._record_hls("https://cdn.example/master.m3u8", tmp_path, None))
    assert len(spawned) == 1
    assert seen["input"].startswith("http://127.0.0.1:")
    assert "#EXT-X-STREAM-INF" not in seen["text"]
    assert "cdn.example" not in seen["text"]
    assert "/media/" in seen["text"]


def test_remux_viewer_rejects_master_with_nested_private_variant(tmp_path, monkeypatch):
    bodies = {
        "https://cdn.example/live.m3u8": _master_body(),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nhttp://127.0.0.3/seg.ts\n"
        ),
    }
    status, _, spawned, seen, calls = _run_remux_viewer(
        tmp_path, monkeypatch, bodies, "application/vnd.apple.mpegurl",
    )
    assert status == 503
    assert spawned == []
    assert "input" not in seen
    assert calls == [
        "https://cdn.example/live.m3u8",
        "https://cdn.example/variant.m3u8",
    ]


def test_remux_viewer_accepts_master_with_public_variant(tmp_path, monkeypatch):
    bodies = {
        "https://cdn.example/live.m3u8": _master_body(),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg.ts\n"
        ),
    }
    status, _, spawned, seen, calls = _run_remux_viewer(
        tmp_path, monkeypatch, bodies, "application/vnd.apple.mpegurl",
    )
    assert status == 200
    assert len(spawned) == 1
    assert seen["input"].startswith("http://127.0.0.1:")
    assert "#EXT-X-STREAM-INF" not in seen["text"]
    assert "cdn.example" not in seen["text"]
    assert "/media/" in seen["text"]
    assert calls == [
        "https://cdn.example/live.m3u8",
        "https://cdn.example/variant.m3u8",
    ]


# --- W-02: ffmpeg no puede seguir redirecciones de segmentos/claves/mapas a hosts privados ---


def _start_test_http_server(handler_fn):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            handler_fn(self)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True,
    )
    thread.start()
    return server, thread, server.server_address[1]


def _stop_test_http_server(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def test_local_validated_playlist_proxy_blocks_private_redirects_and_allows_public():
    import re
    from urllib.error import HTTPError
    from core import url_safety

    private_hits: list[str] = []
    seen_checks: list[str] = []
    upstream_headers: list[tuple[str, dict[str, str]]] = []

    def private_handler(req):
        private_hits.append(req.path)
        req.send_response(200)
        req.send_header("Content-Length", "6")
        req.end_headers()
        req.wfile.write(b"SECRET")

    priv_srv, priv_thread, priv_port = _start_test_http_server(private_handler)

    bodies = {
        "/key.bin": b"KEY",
        "/map.mp4": b"MAP",
        "/seg.ts": b"SEGMENT",
        "/real-seg.ts": b"REAL",
    }

    def upstream_handler(req):
        path = req.path.split("?", 1)[0]
        upstream_headers.append((path, {k.lower(): v for k, v in req.headers.items()}))
        if path in bodies:
            data = bodies[path]
            req.send_response(200)
            req.send_header("Content-Type", "application/octet-stream")
            req.send_header("Content-Length", str(len(data)))
            req.end_headers()
            req.wfile.write(data)
        elif path == "/public-redirect":
            req.send_response(302)
            req.send_header("Location", "/real-seg.ts")
            req.send_header("Content-Length", "0")
            req.end_headers()
        elif path == "/private-redirect":
            req.send_response(302)
            req.send_header("Location", f"http://127.0.0.1:{priv_port}/secret-seg.ts")
            req.send_header("Content-Length", "0")
            req.end_headers()
        elif path == "/private-redirect-loopback2":
            req.send_response(302)
            req.send_header("Location", f"http://127.0.0.2:{priv_port}/secret-seg.ts")
            req.send_header("Content-Length", "0")
            req.end_headers()
        else:
            req.send_response(404)
            req.send_header("Content-Length", "0")
            req.end_headers()

    up_srv, up_thread, up_port = _start_test_http_server(upstream_handler)
    up_base = f"http://127.0.0.1:{up_port}"

    async def validate(url: str) -> bool:
        seen_checks.append(url)
        return url.startswith(up_base + "/")

    playlist = "\n".join([
        "#EXTM3U",
        f'#EXT-X-KEY:METHOD=AES-128,URI="{up_base}/key.bin"',
        f'#EXT-X-MAP:URI="{up_base}/map.mp4"',
        "#EXTINF:2,",
        f"{up_base}/seg.ts",
        "#EXTINF:2,",
        f"{up_base}/public-redirect",
        "#EXTINF:2,",
        f"{up_base}/private-redirect",
        "#EXTINF:2,",
        f"{up_base}/private-redirect-loopback2",
        "",
    ])
    try:
        with url_safety.local_validated_playlist_url(
            {"/playlist.m3u8": playlist},
            validate=validate,
            headers={"Referer": "https://ref.example/", "User-Agent": "TestUA"},
        ) as local_url:
            with urlopen(local_url, timeout=5) as resp:
                served = resp.read().decode("utf-8")
            assert up_base not in served
            assert f"127.0.0.1:{priv_port}" not in served
            # La extensión original se conserva (ffmpeg rechaza segmentos sin extensión).
            assert "/media/0.bin" in served
            assert "/media/1.mp4" in served
            assert "/media/2.ts" in served
            media_urls = re.findall(
                r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", served,
            )
            assert len(media_urls) == 6
            results = []
            for media_url in media_urls:
                try:
                    with urlopen(media_url, timeout=5) as resp:
                        results.append((resp.status, resp.read()))
                except HTTPError as exc:
                    results.append((exc.code, b""))
            assert results == [
                (200, b"KEY"),
                (200, b"MAP"),
                (200, b"SEGMENT"),
                (200, b"REAL"),
                (403, b""),
                (403, b""),
            ]
            assert f"http://127.0.0.1:{priv_port}/secret-seg.ts" in seen_checks
            assert f"http://127.0.0.2:{priv_port}/secret-seg.ts" in seen_checks
            assert private_hits == []
            by_path = dict(upstream_headers)
            assert by_path["/seg.ts"]["referer"] == "https://ref.example/"
            assert by_path["/seg.ts"]["user-agent"] == "TestUA"
    finally:
        _stop_test_http_server(up_srv, up_thread)
        _stop_test_http_server(priv_srv, priv_thread)


def test_posts_hls_segment_and_key_redirect_to_private_never_reach_private_host(
    monkeypatch, tmp_path,
):
    import re
    from urllib.error import HTTPError
    from core import posts

    private_hits: list[str] = []

    def private_handler(req):
        private_hits.append(req.path)
        req.send_response(200)
        req.send_header("Content-Length", "6")
        req.end_headers()
        req.wfile.write(b"SECRET")

    priv_srv, priv_thread, priv_port = _start_test_http_server(private_handler)

    def upstream_handler(req):
        path = req.path.split("?", 1)[0]
        if path in ("/seg.ts", "/key.bin"):
            req.send_response(302)
            req.send_header(
                "Location", f"http://127.0.0.1:{priv_port}/secret{path}",
            )
            req.send_header("Content-Length", "0")
            req.end_headers()
        else:
            req.send_response(404)
            req.send_header("Content-Length", "0")
            req.end_headers()

    up_srv, up_thread, up_port = _start_test_http_server(upstream_handler)
    up_base = f"http://127.0.0.1:{up_port}"

    async def fake_safe(url: str) -> bool:
        return url == "https://cdn.example/live.m3u8" or url.startswith(up_base + "/")

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    playlist = (
        "#EXTM3U\n"
        f'#EXT-X-KEY:METHOD=AES-128,URI="{up_base}/key.bin"\n'
        "#EXTINF:2,\n"
        f"{up_base}/seg.ts\n"
    ).encode("utf-8")
    session = _FollowingSession(
        {},
        lambda _url: _Resp(
            200, body=playlist, content_type="application/vnd.apple.mpegurl",
        ),
    )
    conn = SimpleNamespace(session=session, headers={})
    statuses: list[int] = []
    served: dict[str, str] = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        with urlopen(source, timeout=5) as resp:
            served["text"] = resp.read().decode("utf-8")
        assert up_base not in served["text"]
        assert f"127.0.0.1:{priv_port}" not in served["text"]
        media_urls = re.findall(
            r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", served["text"],
        )
        assert len(media_urls) == 2
        for media_url in media_urls:
            try:
                with urlopen(media_url, timeout=5) as resp:
                    resp.read()
            except HTTPError as exc:
                statuses.append(exc.code)
        return False

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    try:
        ok = asyncio.run(posts._download_video(
            conn, "https://cdn.example/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
        ))
        assert ok is False
        assert statuses == [403, 403]
        assert private_hits == []
        assert not (tmp_path / "v.mp4").exists()
    finally:
        _stop_test_http_server(up_srv, up_thread)
        _stop_test_http_server(priv_srv, priv_thread)


def test_posts_hls_master_rejects_duplicate_uri_attribute_before_ffmpeg(monkeypatch, tmp_path):
    from core import posts

    async def fake_safe(u: str) -> bool:
        return _host_is_public(u)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    bodies = {
        "https://cdn.example/master.m3u8": (
            "#EXTM3U\n"
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Audio",DEFAULT=YES,'
            'URI="https://cdn.example/decoy-audio.m3u8",'
            'URI="https://cdn.example/evil-audio.m3u8"\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=900000,AUDIO="aud"\n'
            "variant.m3u8\n"
        ),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-v.ts\n"
        ),
        "https://cdn.example/decoy-audio.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg-a.ts\n"
        ),
        "https://cdn.example/evil-audio.m3u8": (
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nhttp://127.0.0.1/evil.ts\n"
        ),
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert "https://cdn.example/evil-audio.m3u8" not in session.calls


def test_local_validated_playlist_proxy_refuses_hls_playlist_body_on_media_route():
    import re
    from urllib.error import HTTPError
    from core import url_safety

    private_url = "http://127.0.0.1/evil.ts"

    def upstream_handler(req):
        path = req.path.split("?", 1)[0]
        if path == "/nested.m3u8":
            body = f"#EXTM3U\n#EXTINF:2,\n{private_url}\n".encode("utf-8")
            req.send_response(200)
            req.send_header("Content-Type", "application/vnd.apple.mpegurl")
            req.send_header("Content-Length", str(len(body)))
            req.end_headers()
            req.wfile.write(body)
        else:
            req.send_response(404)
            req.send_header("Content-Length", "0")
            req.end_headers()

    up_srv, up_thread, up_port = _start_test_http_server(upstream_handler)
    up_base = f"http://127.0.0.1:{up_port}"

    async def validate(url: str) -> bool:
        return url.startswith(up_base + "/")

    playlist = f"#EXTM3U\n#EXTINF:2,\n{up_base}/nested.m3u8\n"
    try:
        with url_safety.local_validated_playlist_url(
            {"/playlist.m3u8": playlist}, validate=validate,
        ) as local_url:
            with urlopen(local_url, timeout=5) as resp:
                served = resp.read().decode("utf-8")
            assert up_base not in served
            media_url = re.search(
                r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", served,
            ).group(0)
            with pytest.raises(HTTPError) as excinfo:
                urlopen(media_url, timeout=5).read()
            assert excinfo.value.code != 200
            assert private_url.encode() not in excinfo.value.read()
    finally:
        _stop_test_http_server(up_srv, up_thread)


def test_local_validated_playlist_proxy_preserves_extension_from_query():
    import re
    from core import url_safety

    def upstream_handler(req):
        path = req.path.split("?", 1)[0]
        if path == "/get":
            body = b"QUERYSEG"
            req.send_response(200)
            req.send_header("Content-Type", "video/mp2t")
            req.send_header("Content-Length", str(len(body)))
            req.end_headers()
            req.wfile.write(body)
        else:
            req.send_response(404)
            req.send_header("Content-Length", "0")
            req.end_headers()

    up_srv, up_thread, up_port = _start_test_http_server(upstream_handler)
    up_base = f"http://127.0.0.1:{up_port}"

    async def validate(url: str) -> bool:
        return url.startswith(up_base + "/")

    playlist = f"#EXTM3U\n#EXTINF:2,\n{up_base}/get?file=seg.ts\n"
    try:
        with url_safety.local_validated_playlist_url(
            {"/playlist.m3u8": playlist}, validate=validate,
        ) as local_url:
            with urlopen(local_url, timeout=5) as resp:
                served = resp.read().decode("utf-8")
            assert "/media/0.ts" in served
            media_url = re.search(
                r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", served,
            ).group(0)
            with urlopen(media_url, timeout=5) as resp:
                assert resp.read() == b"QUERYSEG"
    finally:
        _stop_test_http_server(up_srv, up_thread)


# --- W-03: tope de tamaño y descarga en streaming (sin leer el cuerpo entero) ---


class _ChunkedBody:
    def __init__(self, data: bytes, chunk_size: int):
        self.data = data
        self.chunk_size = chunk_size
        self.consumed = 0

    async def iter_chunked(self, _size: int):
        for offset in range(0, len(self.data), self.chunk_size):
            chunk = self.data[offset:offset + self.chunk_size]
            self.consumed += len(chunk)
            yield chunk


class _TrackedResp:
    def __init__(
        self, data: bytes, content_type: str, chunk_size: int,
    ):
        self.status = 200
        self.headers = {"Content-Type": content_type}
        self.content_type = content_type
        self._data = data
        self.content = _ChunkedBody(data, chunk_size)
        self.read_calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def read(self) -> bytes:
        self.read_calls += 1
        return self._data


class _TrackedSession:
    def __init__(self, data: bytes, content_type: str, chunk_size: int = 64 * 1024):
        self.data = data
        self.content_type = content_type
        self.chunk_size = chunk_size
        self.responses: list[_TrackedResp] = []

    def get(self, url, **kwargs):
        resp = _TrackedResp(self.data, self.content_type, self.chunk_size)
        self.responses.append(resp)
        return resp


def test_posts_direct_video_over_limit_rejected_without_reading_whole_body(
    monkeypatch, tmp_path,
):
    from core import posts

    async def fake_safe(_url: str) -> bool:
        return True

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "safe_remote_url", fake_safe)
    limit = 256 * 1024
    monkeypatch.setattr(posts.profiles, "MAX_VIDEO_BYTES", limit)
    chunk = 64 * 1024
    body = _MP4[:64] + b"v" * (4 * 1024 * 1024)
    session = _TrackedSession(body, "video/mp4", chunk_size=chunk)
    conn = SimpleNamespace(session=session, headers={})
    target = tmp_path / "v.mp4"
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/video.mp4", target, "ffmpeg", "",
    ))
    assert ok is False
    assert not target.exists()
    assert not (tmp_path / "v.part").exists()
    assert not (tmp_path / "v.part.mp4").exists()
    assert session.responses
    assert all(resp.read_calls == 0 for resp in session.responses)
    for resp in session.responses:
        assert resp.content.consumed <= limit + 2 * chunk


def test_posts_direct_video_fallback_streams_to_target_without_full_read(
    monkeypatch, tmp_path,
):
    from core import posts

    async def fake_safe(_url: str) -> bool:
        return True

    async def fake_profile_download(*_args, **_kwargs) -> bool:
        return False

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts.profiles, "_download_video", fake_profile_download)
    body = _MP4 + b"v" * (512 * 1024)
    session = _TrackedSession(body, "video/mp4", chunk_size=64 * 1024)
    conn = SimpleNamespace(session=session, headers={})
    target = tmp_path / "v.mp4"
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/video.mp4", target, "ffmpeg", "",
    ))
    assert ok is True
    assert target.read_bytes() == body
    assert len(session.responses) == 1
    assert session.responses[0].read_calls == 0
    assert session.responses[0].content.consumed == len(body)


def test_posts_manifest_over_limit_rejected_without_full_read(monkeypatch):
    from core import posts

    async def fake_safe(_url: str) -> bool:
        return True

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts, "MAX_MANIFEST_BYTES", 4096)
    body = b"#EXTM3U\n" + (b"#EXTINF:2,\nseg.ts\n" * 1000)
    session = _TrackedSession(body, "application/vnd.apple.mpegurl", chunk_size=1024)
    conn = SimpleNamespace(session=session, headers={})
    assert asyncio.run(posts._validate_media_manifest(
        conn, "https://cdn.example/live.m3u8",
    )) is False
    assert len(session.responses) == 1
    resp = session.responses[0]
    assert resp.read_calls == 0
    assert resp.content.consumed <= 4096 + 1024
    assert resp.content.consumed < len(body)


def test_posts_hls_child_over_limit_rejected_before_ffmpeg(monkeypatch, tmp_path):
    from core import posts

    async def fake_safe(_url: str) -> bool:
        return True

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts, "MAX_MANIFEST_BYTES", 4096)
    bodies = {
        "https://cdn.example/master.m3u8": _master_body(),
        "https://cdn.example/variant.m3u8": (
            "#EXTM3U\n" + ("#EXTINF:2,\nseg.ts\n" * 1000)
        ),
    }
    session = _hls_session(bodies)
    conn = SimpleNamespace(session=session, headers={})
    ffmpeg_calls = []
    monkeypatch.setattr(posts, "_run_ffmpeg_hls", _fake_ffmpeg_writes_mp4(ffmpeg_calls))
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/master.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is False
    assert ffmpeg_calls == []
    assert set(session.calls) == {
        "https://cdn.example/master.m3u8",
        "https://cdn.example/variant.m3u8",
    }


def test_amateurtv_fetch_text_over_limit_rejected_without_full_read(monkeypatch):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(_url: str) -> bool:
        return True

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    monkeypatch.setattr(amateurtv_module, "MAX_MANIFEST_BYTES", 4096)
    body = b"#EXTM3U\n" + (b"#EXTINF:2,\nseg.ts\n" * 1000)
    session = _TrackedSession(body, "application/vnd.apple.mpegurl", chunk_size=1024)
    platform = AmateurTVPlatform(session, {})
    platform.api_min_interval = 0
    assert asyncio.run(platform._fetch_text("https://cdn.example/live.m3u8")) is None
    assert len(session.responses) == 1
    resp = session.responses[0]
    assert resp.read_calls == 0
    assert resp.content.consumed <= 4096 + 1024
    assert resp.content.consumed < len(body)


# --- W-04: resolver relativas contra la URL final y normalizar el inicio de la lista ---


@pytest.mark.parametrize("prefix", [
    "\n",
    "\r\n\n",
    "\ufeff",
    "\ufeff \t\r\n",
    "  \r\n\ufeff\n",
])
def test_hls_rewrite_normalizes_leading_bom_and_blank_lines(prefix):
    from core import url_safety

    playlist = prefix + "#EXTM3U\n#EXTINF:2,\nseg.ts\n"
    assert url_safety.is_hls_playlist(playlist)
    out = url_safety.rewrite_hls_playlist_urls(
        playlist, "https://cdn.example/a/live.m3u8",
    )
    assert out.startswith("#EXTM3U\n")
    assert "\ufeff" not in out.splitlines()[0]
    assert "\nhttps://cdn.example/a/seg.ts\n" in out


def test_local_validated_playlist_normalizes_leading_bom_and_blank_lines():
    import re
    from core import url_safety

    async def validate(url: str) -> bool:
        return _host_is_public(url)

    # local_validated_playlist_url puede recibir texto directo (no reescrito).
    playlist = "\ufeff \r\n\n#EXTM3U\n#EXTINF:2,\nseg.ts\n"
    with url_safety.local_validated_playlist_url(
        playlist, validate=validate,
    ) as local_url:
        with urlopen(local_url, timeout=5) as resp:
            served = resp.read().decode("utf-8")
    assert served.startswith("#EXTM3U\n")
    assert "\ufeff" not in served.splitlines()[0]
    assert re.search(r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/0", served)


def _redirecting_hls_server(routes, requested):
    def handler(req):
        path = req.path.split("?", 1)[0]
        requested.append(path)
        entry = routes.get(path)
        if entry is None:
            req.send_response(404)
            req.send_header("Content-Length", "0")
            req.end_headers()
            return
        status, headers, body = entry
        req.send_response(status)
        for key, value in headers.items():
            req.send_header(key, value)
        req.send_header("Content-Length", str(len(body)))
        req.end_headers()
        if body:
            req.wfile.write(body)

    return handler


def test_posts_hls_redirected_playlist_resolves_relatives_against_final_url(
    monkeypatch, tmp_path,
):
    import re
    import aiohttp
    from core import posts

    requested: list[str] = []
    playlist = b"#EXTM3U\n#EXTINF:2,\nseg.ts\n"
    routes = {
        "/a/live.m3u8": (302, {"Location": "/b/media/live.m3u8"}, b""),
        "/b/media/live.m3u8": (
            200, {"Content-Type": "application/vnd.apple.mpegurl"}, playlist,
        ),
        "/b/media/seg.ts": (200, {"Content-Type": "video/mp2t"}, b"SEG-FINAL"),
    }
    srv, thread, port = _start_test_http_server(
        _redirecting_hls_server(routes, requested),
    )
    up_base = f"http://127.0.0.1:{port}"

    async def fake_safe(url: str) -> bool:
        return url.startswith(up_base + "/")

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    seen: dict[str, bytes] = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        with urlopen(source, timeout=5) as resp:
            text = resp.read().decode("utf-8")
        assert text.startswith("#EXTM3U\n")
        media = re.search(
            r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", text,
        )
        assert media is not None
        with urlopen(media.group(0), timeout=5) as resp:
            seen["body"] = resp.read()
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)

    async def run():
        async with aiohttp.ClientSession() as session:
            conn = SimpleNamespace(session=session, headers={})
            return await posts._download_video(
                conn, f"{up_base}/a/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
            )

    try:
        ok = asyncio.run(run())
        assert ok is True
        assert seen["body"] == b"SEG-FINAL"
        assert "/b/media/seg.ts" in requested
        assert "/a/seg.ts" not in requested
    finally:
        _stop_test_http_server(srv, thread)


def test_posts_hls_redirected_variant_resolves_relatives_against_final_url(
    monkeypatch, tmp_path,
):
    import re
    import aiohttp
    from core import posts

    requested: list[str] = []
    routes = {
        "/a/live.m3u8": (
            200, {"Content-Type": "application/vnd.apple.mpegurl"},
            b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000\nvariant.m3u8\n",
        ),
        "/a/variant.m3u8": (302, {"Location": "/b/media/variant.m3u8"}, b""),
        "/b/media/variant.m3u8": (
            200, {"Content-Type": "application/vnd.apple.mpegurl"},
            b"#EXTM3U\n#EXTINF:2,\nseg.ts\n",
        ),
        "/b/media/seg.ts": (200, {"Content-Type": "video/mp2t"}, b"SEG-CHILD"),
    }
    srv, thread, port = _start_test_http_server(
        _redirecting_hls_server(routes, requested),
    )
    up_base = f"http://127.0.0.1:{port}"

    async def fake_safe(url: str) -> bool:
        return url.startswith(up_base + "/")

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    seen: dict[str, bytes] = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        with urlopen(source, timeout=5) as resp:
            text = resp.read().decode("utf-8")
        assert text.startswith("#EXTM3U\n")
        media = re.search(
            r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", text,
        )
        assert media is not None
        with urlopen(media.group(0), timeout=5) as resp:
            seen["body"] = resp.read()
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)

    async def run():
        async with aiohttp.ClientSession() as session:
            conn = SimpleNamespace(session=session, headers={})
            return await posts._download_video(
                conn, f"{up_base}/a/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
            )

    try:
        ok = asyncio.run(run())
        assert ok is True
        assert seen["body"] == b"SEG-CHILD"
        assert "/b/media/seg.ts" in requested
        assert "/a/seg.ts" not in requested
    finally:
        _stop_test_http_server(srv, thread)


def test_posts_hls_normalizes_leading_bom_and_blank_lines_before_ffmpeg(
    monkeypatch, tmp_path,
):
    from core import posts

    async def fake_safe(_url: str) -> bool:
        return True

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    playlist = (
        "\ufeff \r\n\n#EXTM3U\n#EXTINF:2,\nseg.ts\n"
    ).encode("utf-8")
    session = _FollowingSession(
        {},
        lambda _url: _Resp(
            200, body=playlist, content_type="application/vnd.apple.mpegurl",
        ),
    )
    conn = SimpleNamespace(session=session, headers={})
    served: dict[str, str] = {}

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        with urlopen(source, timeout=5) as resp:
            served["text"] = resp.read().decode("utf-8")
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)
    ok = asyncio.run(posts._download_video(
        conn, "https://cdn.example/live.m3u8", tmp_path / "v.mp4", "ffmpeg", "",
    ))
    assert ok is True
    assert served["text"].startswith("#EXTM3U\n")
    assert "\ufeff" not in served["text"].splitlines()[0]


def test_amateurtv_record_hls_redirected_playlist_uses_final_url(monkeypatch, tmp_path):
    import re
    import aiohttp
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    requested: list[str] = []
    routes = {
        "/a/live.m3u8": (302, {"Location": "/b/media/live.m3u8"}, b""),
        "/b/media/live.m3u8": (
            200, {"Content-Type": "application/vnd.apple.mpegurl"},
            b"#EXTM3U\n#EXTINF:2,\nseg.m4s\n",
        ),
        "/b/media/seg.m4s": (
            200, {"Content-Type": "video/iso.segment"}, b"AMATEUR-SEG",
        ),
    }
    srv, thread, port = _start_test_http_server(
        _redirecting_hls_server(routes, requested),
    )
    up_base = f"http://127.0.0.1:{port}"

    async def fake_safe(url: str) -> bool:
        return url.startswith(up_base + "/")

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    seen: dict[str, bytes] = {}

    class _FakeProc:
        returncode = 0

        def terminate(self):
            pass

        async def wait(self):
            return 0

        def kill(self):
            pass

    async def fake_exec(*args, **kwargs):
        source = args[args.index("-i") + 1]
        with urlopen(source, timeout=5) as resp:
            text = resp.read().decode("utf-8")
        assert text.startswith("#EXTM3U\n")
        media = re.search(
            r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?", text,
        )
        assert media is not None
        with urlopen(media.group(0), timeout=5) as resp:
            seen["body"] = resp.read()
        return _FakeProc()

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)

    async def run():
        async with aiohttp.ClientSession() as session:
            platform = AmateurTVPlatform(session, {"ffmpeg_path": "ffmpeg"})
            platform.api_min_interval = 0
            await platform._record_hls(f"{up_base}/a/live.m3u8", tmp_path, None)

    try:
        asyncio.run(run())
        assert seen["body"] == b"AMATEUR-SEG"
        assert "/b/media/seg.m4s" in requested
        assert "/a/seg.m4s" not in requested
    finally:
        _stop_test_http_server(srv, thread)


def test_api_remux_playlist_resolves_relatives_against_final_url(monkeypatch):
    import api
    from platforms.base import MediaFetchResult

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(api, "_safe_remote_url", fake_safe)
    calls: list[str] = []

    class Conn:
        headers = {"User-Agent": "TestUA"}

        async def _media_fetch(self, url, headers=None, timeout=20, lane="recording"):
            calls.append(url)
            return MediaFetchResult(
                200,
                "application/vnd.apple.mpegurl",
                b"#EXTM3U\n#EXTINF:2,\nseg.ts\n",
                "https://cdn.example/b/media/live.m3u8",
            )

    playlists = asyncio.run(api._fetch_validated_remux_playlist(
        Conn(), "https://cdn.example/a/live.m3u8",
    ))
    assert playlists is not None
    assert calls == ["https://cdn.example/a/live.m3u8"]
    served = playlists["/playlist.m3u8"]
    assert "https://cdn.example/b/media/seg.ts" in served
    assert "/a/seg.ts" not in served


def test_base_media_fetch_exposes_final_url_after_redirect(monkeypatch):
    import platforms.base as base_module
    from platforms.base import BasePlatform

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)

    class _SyncResp:
        def __init__(self, status, headers, body=b""):
            self.status_code = status
            self.headers = dict(headers)
            self.content = body

    class FakeSession:
        def __init__(self, **options):
            pass

        def get(self, url, headers=None, timeout=None, **kwargs):
            if url.endswith("/a/live.m3u8"):
                return _SyncResp(302, {"location": "/b/media/live.m3u8"})
            if url.endswith("/b/media/live.m3u8"):
                return _SyncResp(
                    200, {"content-type": "application/vnd.apple.mpegurl"},
                    b"#EXTM3U\n",
                )
            return _SyncResp(404, {})

    monkeypatch.setattr(base_module, "SyncBrowserSession", FakeSession)

    class Plat(BasePlatform):
        def __init__(self):
            self.session = None
            self.settings = {}
            self.headers = {"User-Agent": "test"}
            self._browser_session = None

        async def get_stream_url(self, username):
            return None

    result = asyncio.run(Plat()._media_fetch("https://cdn.example/a/live.m3u8"))
    assert result == (200, "application/vnd.apple.mpegurl", b"#EXTM3U\n")
    assert result.final_url == "https://cdn.example/b/media/live.m3u8"


# --- W-05: token por descarga y cierre garantizado del servidor loopback ---


def _port_is_closed(port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def test_local_validated_playlist_requires_path_token_bound_to_download():
    import re
    from urllib.error import HTTPError
    from core import url_safety

    async def validate(url: str) -> bool:
        return _host_is_public(url)

    playlist_a = "#EXTM3U\n#EXTINF:2,\nhttps://cdn.example/a.ts\n"
    playlist_b = "#EXTM3U\n#EXTINF:2,\nhttps://cdn.example/b.ts\n"
    with url_safety.local_validated_playlist_url(
        {"/playlist.m3u8": playlist_a}, validate=validate,
    ) as url_a, url_safety.local_validated_playlist_url(
        {"/playlist.m3u8": playlist_b}, validate=validate,
    ) as url_b:
        parts_a = urlsplit(url_a)
        parts_b = urlsplit(url_b)
        assert parts_a.port != parts_b.port
        segments_a = [part for part in parts_a.path.split("/") if part]
        segments_b = [part for part in parts_b.path.split("/") if part]
        # La ruta es /<token>/playlist.m3u8: el token no es trivial ni fijo.
        assert len(segments_a) == 2 and segments_a[1] == "playlist.m3u8"
        assert len(segments_b) == 2 and segments_b[1] == "playlist.m3u8"
        token_a, token_b = segments_a[0], segments_b[0]
        assert token_a != token_b
        assert len(token_a) >= 24 and len(token_b) >= 24

        with urlopen(url_a, timeout=5) as resp:
            served = resp.read().decode("utf-8")
        assert "#EXTM3U" in served
        assert "cdn.example" not in served
        media_match = re.search(
            r"http://127\.0\.0\.1:\d+/[^/]+/media/\d+\.[A-Za-z0-9]{1,8}", served,
        )
        assert media_match is not None
        assert media_match.group(0).startswith(
            f"http://127.0.0.1:{parts_a.port}/{token_a}/",
        )

        base_a = f"http://127.0.0.1:{parts_a.port}"
        unauthorized = [
            f"{base_a}/playlist.m3u8",
            f"{base_a}/media/0.ts",
            f"{base_a}/wrong-token/playlist.m3u8",
            f"{base_a}/{token_b}/playlist.m3u8",
            f"{base_a}/{token_b}/media/0.ts",
        ]
        for bad_url in unauthorized:
            with pytest.raises(HTTPError) as excinfo:
                urlopen(bad_url, timeout=5).read()
            assert excinfo.value.code in (403, 404)
            assert b"#EXTM3U" not in excinfo.value.read()
        port_a, port_b = parts_a.port, parts_b.port

    assert _port_is_closed(port_a)
    assert _port_is_closed(port_b)


def test_local_validated_playlist_closes_server_on_exception_and_cancellation():
    from core import url_safety

    async def validate(url: str) -> bool:
        return _host_is_public(url)

    playlist = "#EXTM3U\n#EXTINF:2,\nhttps://cdn.example/seg.ts\n"
    with pytest.raises(RuntimeError):
        with url_safety.local_validated_playlist_url(
            {"/playlist.m3u8": playlist}, validate=validate,
        ) as local_url:
            error_port = urlsplit(local_url).port
            raise RuntimeError("fallo simulado")
    assert _port_is_closed(error_port)

    async def run_cancelled():
        started = asyncio.Event()
        state = {}

        async def worker():
            with url_safety.local_validated_playlist_url(
                {"/playlist.m3u8": playlist}, validate=validate,
            ) as local_url:
                state["url"] = local_url
                started.set()
                await asyncio.sleep(60)

        task = asyncio.create_task(worker())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return urlsplit(state["url"]).port

    cancel_port = asyncio.run(run_cancelled())
    assert _port_is_closed(cancel_port)


def test_concurrent_validated_playlist_downloads_do_not_cross(monkeypatch, tmp_path):
    import re
    import threading
    from core import posts

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    playlists = {
        "https://a.example/live.m3u8": (
            b"#EXTM3U\n#EXTINF:2,\nseg-a.ts\n"
        ),
        "https://b.example/live.m3u8": (
            b"#EXTM3U\n#EXTINF:2,\nseg-b.m4s\n"
        ),
    }

    def handler(url: str):
        body = playlists.get(url)
        if body is None:
            return _Resp(404, body=b"", content_type="text/plain")
        return _Resp(
            200, body=body, content_type="application/vnd.apple.mpegurl",
        )

    session = _FollowingSession({}, handler)
    barrier = threading.Barrier(2, timeout=10)
    results: list[tuple[str, str]] = []
    lock = threading.Lock()

    def fake_ffmpeg(ffmpeg_bin, source, tmp, referer):
        barrier.wait()
        with urlopen(source, timeout=5) as resp:
            text = resp.read().decode("utf-8")
        with lock:
            results.append((source, text))
        Path(tmp).write_bytes(_MP4)
        return True

    monkeypatch.setattr(posts, "_run_ffmpeg_hls", fake_ffmpeg)

    async def run():
        conn_a = SimpleNamespace(session=session, headers={})
        conn_b = SimpleNamespace(session=session, headers={})
        return await asyncio.gather(
            posts._download_video(
                conn_a, "https://a.example/live.m3u8", tmp_path / "a.mp4", "ffmpeg", "",
            ),
            posts._download_video(
                conn_b, "https://b.example/live.m3u8", tmp_path / "b.mp4", "ffmpeg", "",
            ),
        )

    assert asyncio.run(run()) == [True, True]
    assert len(results) == 2
    parsed = [urlsplit(source) for source, _text in results]
    assert parsed[0].port != parsed[1].port
    tokens = [parts.path.split("/")[1] for parts in parsed]
    assert tokens[0] != tokens[1]
    by_ext = {}
    for (source, text), parts, token in zip(results, parsed, tokens):
        assert f"http://127.0.0.1:{parts.port}/{token}/" in text
        assert "a.example" not in text and "b.example" not in text
        media = re.search(r"/media/0\.[A-Za-z0-9]+", text)
        assert media is not None
        by_ext[media.group(0)] = text
    assert "/media/0.ts" in by_ext and "/media/0.m4s" in by_ext
    assert "seg-a.ts" not in by_ext["/media/0.m4s"]
    assert "seg-b.m4s" not in by_ext["/media/0.ts"]


def test_stop_remux_entry_closes_playlist_server_even_if_cancelled(tmp_path):
    import api
    from core import url_safety

    async def validate(url: str) -> bool:
        return _host_is_public(url)

    out = tmp_path / "remux"
    out.mkdir()
    playlist = "#EXTM3U\n#EXTINF:2,\nhttps://cdn.example/seg.ts\n"

    async def run():
        started = asyncio.Event()
        cm = url_safety.local_validated_playlist_url(
            {"/playlist.m3u8": playlist}, validate=validate,
        )
        local_url = cm.__enter__()
        port = urlsplit(local_url).port

        class FakeProc:
            returncode = None

            def terminate(self):
                pass

            async def kill(self):
                pass

            async def wait(self):
                started.set()
                await asyncio.sleep(60)

        log = open(out / "ffmpeg.log", "ab")
        r = {
            "proc": FakeProc(), "feed": None, "dir": out, "log": log,
            "playlist_cm": cm,
        }
        try:
            task = asyncio.create_task(api._stop_remux_entry(r))
            await asyncio.wait_for(started.wait(), timeout=2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            if r.get("playlist_cm") is not None:
                r["playlist_cm"].__exit__(None, None, None)
            if r.get("log") is not None:
                r["log"].close()
        return port

    assert _port_is_closed(asyncio.run(run()))


def test_local_validated_playlist_rejects_non_ascii_token_path_without_traceback():
    import contextlib
    import io
    import socket
    from core import url_safety

    async def validate(url: str) -> bool:
        return _host_is_public(url)

    playlist = "#EXTM3U\n#EXTINF:2,\nhttps://cdn.example/seg.ts\n"
    with url_safety.local_validated_playlist_url(
        {"/playlist.m3u8": playlist}, validate=validate,
    ) as local_url:
        port = urlsplit(local_url).port
        captured = io.StringIO()
        with contextlib.redirect_stderr(captured):
            for target in (
                b"/\xc3\xa9/playlist.m3u8",
                b"/\xff/playlist.m3u8",
                b"/t\xc3\xb6ken/playlist.m3u8",
            ):
                with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
                    sock.sendall(
                        b"GET " + target + b" HTTP/1.1\r\n"
                        b"Host: 127.0.0.1\r\nConnection: close\r\n\r\n"
                    )
                    response = b""
                    while True:
                        chunk = sock.recv(65536)
                        if not chunk:
                            break
                        response += chunk
                status_line = response.split(b"\r\n", 1)[0]
                assert b" 404 " in status_line
                assert b"#EXTM3U" not in response
            with urlopen(local_url, timeout=5) as resp:
                assert "#EXTM3U" in resp.read().decode("utf-8")
        assert captured.getvalue() == ""


# --- X-04: sugerencias de la revisión W (tope de hijo, fail-closed, AmateurTV, proxy) ---


def test_api_remux_child_over_manifest_limit_rejected(monkeypatch):
    import api
    from platforms.base import MediaFetchResult

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(api, "_safe_remote_url", fake_safe)
    monkeypatch.setattr(api, "MAX_MANIFEST_BYTES", 4096)
    master = (
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=900000\n"
        "variant.m3u8\n"
    ).encode("utf-8")
    child = (
        b"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nseg.ts\n" + (b"#" * 5000)
    )

    class Conn:
        headers = {}

        async def _media_fetch(self, url, headers=None, timeout=20, lane="recording"):
            body = master if url.endswith("master.m3u8") else child
            return MediaFetchResult(200, "application/vnd.apple.mpegurl", body, url)

    assert asyncio.run(api._fetch_validated_remux_playlist(
        Conn(), "https://cdn.example/master.m3u8",
    )) is None


def test_api_remux_playlist_over_manifest_limit_rejected(monkeypatch):
    import api
    from platforms.base import MediaFetchResult

    async def fake_safe(url: str) -> bool:
        return _host_is_public(url)

    monkeypatch.setattr(api, "_safe_remote_url", fake_safe)
    monkeypatch.setattr(api, "MAX_MANIFEST_BYTES", 512)
    body = b"#EXTM3U\n#EXT-X-TARGETDURATION:2\n" + (b"#EXTINF:2,\nseg.ts\n" * 100)

    class Conn:
        headers = {}

        async def _media_fetch(self, url, headers=None, timeout=20, lane="recording"):
            return MediaFetchResult(200, "application/vnd.apple.mpegurl", body, url)

    assert asyncio.run(api._fetch_validated_remux_playlist(
        Conn(), "https://cdn.example/live.m3u8",
    )) is None


def test_hls_embedded_urls_and_allowed_fail_closed_on_malformed_ext_x_line():
    from core import url_safety

    playlist = (
        "#EXTM3U\n"
        '#EXT-X-KEY:METHOD=AES-128,URI="https://cdn.example/key.bin\n'
        "#EXTINF:2,\nseg.ts\n"
    )
    with pytest.raises(ValueError):
        url_safety.hls_embedded_urls(playlist, "https://cdn.example/live.m3u8")

    async def allow_all(_url: str) -> bool:
        return True

    assert not asyncio.run(url_safety.hls_playlist_urls_allowed(
        playlist, "https://cdn.example/live.m3u8", validate=allow_all,
    ))


def test_base_live_rewrite_fails_closed_on_malformed_ext_x_line():
    from platforms.base import BasePlatform

    class Plat(BasePlatform):
        def __init__(self):
            self.settings = {}
            self.headers = {}

        async def get_stream_url(self, username):
            return None

    playlist = (
        "#EXTM3U\n"
        '#EXT-X-KEY:METHOD=AES-128,URI="https://cdn.example/key.bin\n'
        "#EXTINF:2,\nseg.ts\n"
    )
    assert Plat().live_rewrite(playlist, "https://cdn.example/live.m3u8") is None


def test_amateurtv_record_hls_value_error_from_resolve_returns_cleanly(
    monkeypatch, tmp_path, capsys,
):
    import platforms.amateurtv as amateurtv_module
    from platforms.amateurtv import AmateurTVPlatform

    async def fake_safe(_url: str) -> bool:
        return True

    monkeypatch.setattr(amateurtv_module, "safe_remote_url", fake_safe)
    platform = AmateurTVPlatform(None, {"ffmpeg_path": "ffmpeg"})
    # URI entre comillas simples con una comilla doble dentro: pasa la validación de
    # atributos pero `rewrite_hls_playlist_urls` la rechaza con ValueError.
    playlist = (
        "#EXTM3U\n"
        "#EXT-X-KEY:METHOD=AES-128,URI='https://cdn.example/a\"b.key'\n"
        "#EXTINF:2,\nseg.ts\n"
    )

    async def fake_fetch(_url: str) -> str:
        return playlist

    monkeypatch.setattr(platform, "_fetch_text", fake_fetch)
    spawned = []

    async def fake_exec(*args, **kwargs):
        spawned.append(args)
        raise AssertionError("ffmpeg no debería arrancar")

    monkeypatch.setattr(amateurtv_module.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(platform._record_hls("https://cdn.example/live.m3u8", tmp_path, None))
    assert spawned == []
    assert "no se graba" in capsys.readouterr().out


def test_local_validated_playlist_proxy_rejects_media_over_limit(monkeypatch):
    import re
    from urllib.error import HTTPError
    from core import url_safety

    body = b"X" * 500

    def upstream_handler(req):
        req.send_response(200)
        req.send_header("Content-Type", "video/mp2t")
        req.send_header("Content-Length", str(len(body)))
        req.end_headers()
        req.wfile.write(body)

    up_srv, up_thread, up_port = _start_test_http_server(upstream_handler)
    up_base = f"http://127.0.0.1:{up_port}"

    async def validate(url: str) -> bool:
        return url.startswith(up_base + "/")

    monkeypatch.setattr(url_safety, "MAX_LOCAL_MEDIA_BYTES", 128)
    playlist = f"#EXTM3U\n#EXTINF:2,\n{up_base}/seg.ts\n"
    try:
        with url_safety.local_validated_playlist_url(
            {"/playlist.m3u8": playlist}, validate=validate,
        ) as local_url:
            with urlopen(local_url, timeout=5) as resp:
                served = resp.read().decode("utf-8")
            media_url = re.search(
                r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?",
                served,
            ).group(0)
            with pytest.raises(HTTPError) as excinfo:
                urlopen(media_url, timeout=5).read()
            assert excinfo.value.code == 502
    finally:
        _stop_test_http_server(up_srv, up_thread)


def test_local_validated_playlist_proxy_stops_streaming_media_over_limit(monkeypatch):
    import re
    from core import url_safety

    body = b"Y" * (300 * 1024)

    def upstream_handler(req):
        req.send_response(200)
        req.send_header("Content-Type", "video/mp2t")
        req.end_headers()
        req.wfile.write(body)

    up_srv, up_thread, up_port = _start_test_http_server(upstream_handler)
    up_base = f"http://127.0.0.1:{up_port}"

    async def validate(url: str) -> bool:
        return url.startswith(up_base + "/")

    monkeypatch.setattr(url_safety, "MAX_LOCAL_MEDIA_BYTES", 100 * 1024)
    playlist = f"#EXTM3U\n#EXTINF:2,\n{up_base}/seg.ts\n"
    try:
        with url_safety.local_validated_playlist_url(
            {"/playlist.m3u8": playlist}, validate=validate,
        ) as local_url:
            with urlopen(local_url, timeout=5) as resp:
                served = resp.read().decode("utf-8")
            media_url = re.search(
                r"http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]+/media/\d+(?:\.[A-Za-z0-9]{1,8})?",
                served,
            ).group(0)
            with urlopen(media_url, timeout=5) as resp:
                received = resp.read()
            assert 0 < len(received) < len(body)
            assert len(received) <= 100 * 1024
    finally:
        _stop_test_http_server(up_srv, up_thread)
