import asyncio
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from core import posts


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
from core.models_store import clean_settings
from core.posts import PostsState, effective_download_posts, post_dirs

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
        self.calls = []

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        self.calls.append(url)
        return _Resp(self.mapping.get(url, b""))


def test_effective_download_posts_model_override():
    assert effective_download_posts({}, SimpleNamespace(settings={})) is False
    assert effective_download_posts({"download_posts": True}, SimpleNamespace(settings={})) is True
    assert effective_download_posts(
        {"download_posts": True}, SimpleNamespace(settings={"download_posts": False})
    ) is False
    assert effective_download_posts(
        {"download_posts": False}, SimpleNamespace(settings={"download_posts": True})
    ) is True


def test_model_settings_accept_download_posts_boolean():
    assert clean_settings({"download_posts": True})["download_posts"] is True
    assert clean_settings({"download_posts": "0"})["download_posts"] is False
    assert clean_settings({"download_posts": False})["download_posts"] is False


def test_post_dirs_use_recordings_folder_structure(tmp_path):
    dirs = post_dirs(tmp_path, "_NataliA")
    assert dirs["image"] == tmp_path / "NataliA" / "Posts" / "Images"
    assert dirs["video"] == tmp_path / "NataliA" / "Posts" / "Videos"
    assert dirs["avatar"] == tmp_path / "NataliA" / "Profile-Picture"


def test_fetch_chaturbate_only_free_sets_and_links():
    class Conn:
        async def _api_get_json(self, url):
            return 200, {
                "photo_sets": [
                    {"id": 10, "photo_count": 2, "tokens": 0, "fan_club_only": False},
                    {"id": 11, "photo_count": 1, "tokens": 20, "fan_club_only": False},
                    {"id": 12, "photo_count": 1, "tokens": 0, "fan_club_only": True},
                    {"id": 13, "is_video": True, "num_videos": 1, "tokens": 0,
                     "fan_club_only": False},
                ]
            }

        async def photo_video_links(self, set_id):
            return {
                10: ["https://cdn.example/a.jpg", "https://cdn.example/b.jpg"],
                11: ["https://cdn.example/paid.jpg"],
                12: ["https://cdn.example/club.jpg"],
                13: ["https://cdn.example/v.mp4"],
            }[set_id]

    res = asyncio.run(posts._fetch_chaturbate(Conn(), "Model"))
    assert res["ok"] is True
    assert res["avatar_url"].endswith("/ri/Model.jpg")
    assert res.get("avatar_date") is None
    assert [(p["id"], p["kind"], p["url"]) for p in res["posts"]] == [
        ("chaturbate:set:10:0", "photo", "https://cdn.example/a.jpg"),
        ("chaturbate:set:10:1", "photo", "https://cdn.example/b.jpg"),
        ("chaturbate:set:13:0", "video", "https://cdn.example/v.mp4"),
    ]


def test_chaturbate_created_at_desde_ruta_cdn():
    video_url = (
        "https://s3v.highwebmedia.com/uploads/videos/2026/09/27/00/54/abc123/"
        "transcoded/abc123_na.mp4?Policy=xyz"
    )
    photo_url = (
        "https://s3v.highwebmedia.com/uploads/photos/2025/12/19/14/20/def456/original.jpg"
    )
    other_url = "https://cdn.example/a.jpg"

    class Conn:
        async def _api_get_json(self, url):
            return 200, {
                "photo_sets": [
                    {"id": 10, "photo_count": 1, "tokens": 0, "fan_club_only": False},
                    {"id": 13, "is_video": True, "num_videos": 1, "tokens": 0,
                     "fan_club_only": False},
                ]
            }

        async def photo_video_links(self, set_id):
            return {10: [photo_url, other_url], 13: [video_url]}[set_id]

    res = asyncio.run(posts._fetch_chaturbate(Conn(), "ava_williams"))
    by_url = {p["url"]: p for p in res["posts"]}
    assert by_url[video_url]["created_at"] == datetime(2026, 9, 27, 0, 54, tzinfo=timezone.utc)
    assert by_url[photo_url]["created_at"] == datetime(2025, 12, 19, 14, 20, tzinfo=timezone.utc)
    assert by_url[other_url]["created_at"] is None


def test_chaturbate_fecha_cdn_ignora_fechas_invalidas_y_query():
    assert posts._chaturbate_cdn_datetime(
        "https://s3v.highwebmedia.com/uploads/videos/2026/13/27/00/54/x.mp4"
    ) is None
    assert posts._chaturbate_cdn_datetime(
        "https://s3v.highwebmedia.com/download?next=/uploads/videos/2026/09/27/00/54/x.mp4"
    ) is None
    assert posts._chaturbate_cdn_datetime(
        "https://s3v.highwebmedia.com/uploads/photos/2025/12/19/14/20/x.jpg"
    ) == datetime(2025, 12, 19, 14, 20, tzinfo=timezone.utc)


def test_posts_sync_folders_names_state_and_redownload(tmp_path, monkeypatch):
    output = tmp_path / "recordings"
    state_path = tmp_path / ".posts_state.json"
    photo_url = "https://cdn.example/p1.jpg"
    avatar_url = "https://cdn.example/avatar.jpg"
    conn = SimpleNamespace(session=_FakeSession({photo_url: JPEG, avatar_url: JPEG}))
    created = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    async def fake_fetch(_conn, platform, username):
        return {
            "ok": True,
            "avatar_url": avatar_url,
            "posts": [
                {"id": "photo:1", "kind": "photo", "url": photo_url, "created_at": created,
                 "referer": "https://example/"},
                {"id": "video:1", "kind": "video", "url": "https://cdn.example/v.mp4",
                 "created_at": created, "referer": "https://example/"},
            ],
        }

    video_calls = []

    async def fake_video(_conn, _url, target, _ffmpeg, _referer):
        video_calls.append(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        return True

    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    monkeypatch.setattr(posts, "_download_video", fake_video)
    state = PostsState(state_path)
    settings = {"timezone_offset_hours": 0, "timezone_label": "+00_00",
                "filename_template": "{model_username}-{platform}-{DateTime}",
                "download_posts": True, "posts_redownload_missing": False}

    async def run(redownload=False):
        s = {**settings, "posts_redownload_missing": redownload}
        return await posts.sync_model_posts(
            {"chaturbate": conn}, "Chaturbate", "Model", "chaturbate::model",
            {}, s, output, state, "ffmpeg",
        )

    first = asyncio.run(run())
    assert first["ok"] and first["photos"] == 1 and first["videos"] == 1 and first["avatar"] is True
    dirs = post_dirs(output, "Model")
    photos = list(dirs["image"].iterdir())
    videos = list(dirs["video"].iterdir())
    avatars = list(dirs["avatar"].iterdir())
    assert [p.name for p in photos] == ["Model-Chaturbate-2026-01-02T03_04_05+00_00.jpg"]
    assert [p.name for p in videos] == ["Model-Chaturbate-2026-01-02T03_04_05+00_00.mp4"]
    assert len(avatars) == 1 and avatars[0].suffix == ".jpg"
    entry = state.item("chaturbate::model", "photo:1")
    assert entry and entry["path"].endswith(".jpg")
    assert state.item("chaturbate::model", "video:1")
    assert state.avatar("chaturbate::model")["url"] == avatar_url
    assert PostsState(state_path).item("chaturbate::model", "photo:1") is not None

    second = asyncio.run(run())
    assert second["photos"] == 0 and second["videos"] == 0 and second["avatar"] is False
    assert len(list(dirs["image"].iterdir())) == 1

    # El usuario borra los archivos: sin la opción de redescargar no vuelven a bajarse.
    for directory in dirs.values():
        for f in directory.iterdir():
            f.unlink()
    third = asyncio.run(run())
    assert third["photos"] == 0 and third["videos"] == 0 and third["avatar"] is False
    assert not list(dirs["image"].iterdir()) and not list(dirs["video"].iterdir())

    fourth = asyncio.run(run(redownload=True))
    assert fourth["photos"] == 1 and fourth["videos"] == 1 and fourth["avatar"] is True
    assert [p.name for p in dirs["image"].iterdir()] == [
        "Model-Chaturbate-2026-01-02T03_04_05+00_00.jpg"
    ]
    assert len(video_calls) == 2


def test_sync_posts_chaturbate_usa_fecha_del_cdn_en_el_nombre(tmp_path, monkeypatch):
    output = tmp_path / "recordings"
    photo_url = "https://s3v.highwebmedia.com/uploads/photos/2025/12/19/14/20/p.jpg"
    video_url = "https://s3v.highwebmedia.com/uploads/videos/2026/09/27/00/54/v.mp4"

    class Conn:
        def __init__(self):
            self.session = _FakeSession({photo_url: JPEG})

        async def _api_get_json(self, url):
            return 200, {
                "photo_sets": [
                    {"id": 10, "photo_count": 1, "tokens": 0, "fan_club_only": False},
                    {"id": 13, "is_video": True, "num_videos": 1, "tokens": 0,
                     "fan_club_only": False},
                ]
            }

        async def photo_video_links(self, set_id):
            return {10: [photo_url], 13: [video_url]}[set_id]

    async def fake_video(_conn, _url, target, _ffmpeg, _referer):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        return True

    monkeypatch.setattr(posts, "_download_video", fake_video)
    state = PostsState(tmp_path / ".posts_state.json")
    settings = {"timezone_offset_hours": 0, "timezone_label": "+00_00",
                "filename_template": "{model_username}-{platform}-{DateTime}"}
    summary = asyncio.run(posts.sync_model_posts(
        {"chaturbate": Conn()}, "Chaturbate", "ava_williams", "chaturbate::ava_williams",
        {}, settings, output, state, "ffmpeg",
    ))
    assert summary["ok"] and summary["photos"] == 1 and summary["videos"] == 1
    dirs = post_dirs(output, "ava_williams")
    assert [p.name for p in dirs["image"].iterdir()] == [
        "ava_williams-Chaturbate-2025-12-19T14_20_00+00_00.jpg"
    ]
    assert [p.name for p in dirs["video"].iterdir()] == [
        "ava_williams-Chaturbate-2026-09-27T00_54_00+00_00.mp4"
    ]


def test_sync_avatar_usa_fecha_del_perfil_en_el_nombre(tmp_path, monkeypatch):
    output = tmp_path / "recordings"
    avatar_url = "https://cdn.example/avatar.jpg"
    conn = SimpleNamespace(session=_FakeSession({avatar_url: JPEG}))
    when = datetime(2025, 12, 19, 14, 20, tzinfo=timezone.utc)

    async def fake_fetch(_conn, _platform, _username):
        return {"ok": True, "avatar_url": avatar_url, "avatar_date": when, "posts": []}

    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    state = PostsState(tmp_path / ".posts_state.json")
    settings = {"timezone_offset_hours": 0, "timezone_label": "+00_00",
                "filename_template": "{model_username}-{platform}-{DateTime}"}
    summary = asyncio.run(posts.sync_model_posts(
        {"stripchat": conn}, "Stripchat", "Sexymaroc666", "stripchat::sexymaroc666",
        {}, settings, output, state, "ffmpeg",
    ))
    assert summary["ok"] and summary["avatar"] is True
    dirs = post_dirs(output, "Sexymaroc666")
    assert [p.name for p in dirs["avatar"].iterdir()] == [
        "Sexymaroc666-Stripchat-2025-12-19T14_20_00+00_00.jpg"
    ]


def test_sync_avatar_sin_fecha_usa_fecha_de_descarga(tmp_path, monkeypatch):
    import re as _re

    output = tmp_path / "recordings"
    avatar_url = "https://cdn.example/avatar.jpg"
    conn = SimpleNamespace(session=_FakeSession({avatar_url: JPEG}))

    async def fake_fetch(_conn, _platform, _username):
        return {"ok": True, "avatar_url": avatar_url, "display_date": None, "posts": []}

    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    state = PostsState(tmp_path / ".posts_state.json")
    settings = {"timezone_offset_hours": 0, "timezone_label": "+00_00",
                "filename_template": "{model_username}-{platform}-{DateTime}"}
    summary = asyncio.run(posts.sync_model_posts(
        {"stripchat": conn}, "Stripchat", "Model", "stripchat::model",
        {}, settings, output, state, "ffmpeg",
    ))
    assert summary["ok"] and summary["avatar"] is True
    names = [p.name for p in post_dirs(output, "Model")["avatar"].iterdir()]
    assert len(names) == 1
    assert _re.match(r"^Model-Stripchat-\d{4}-\d{2}-\d{2}T\d{2}_\d{2}_\d{2}\+00_00\.jpg$", names[0])


def test_guardar_estado_posts_no_bloquea_el_bucle(tmp_path, monkeypatch):
    import threading
    import time

    async def fake_fetch(_conn, _platform, _username):
        return {"ok": True, "avatar_url": "", "posts": []}

    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    state = PostsState(tmp_path / ".posts_state.json")
    main_thread = threading.get_ident()
    save_threads = []

    def slow_save():
        save_threads.append(threading.get_ident())
        time.sleep(0.08)

    state.save = slow_save

    async def scenario():
        ticks = []

        async def ticker():
            for _ in range(5):
                await asyncio.sleep(0.01)
                ticks.append(True)

        await asyncio.gather(
            posts.sync_model_posts(
                {}, "Chaturbate", "Model", "chaturbate::model", {}, {"download_posts": True},
                tmp_path,
                state,
            ),
            ticker(),
        )
        return ticks

    ticks = asyncio.run(scenario())
    assert save_threads and all(tid != main_thread for tid in save_threads)
    assert len(ticks) == 5


def test_posts_state_ignores_corrupt_file(tmp_path):
    p = tmp_path / ".posts_state.json"
    p.write_text("{broken", encoding="utf-8")
    state = PostsState(p)
    assert state.item("x", "y") is None
    state.set_item("x", "y", {"path": "rel"})
    state.save()
    assert PostsState(p).item("x", "y") == {"path": "rel"}


def test_posts_settings_defaults_and_save(tmp_path):
    from core.config_manager import ConfigManager
    import web_panel as wp

    cm = ConfigManager(tmp_path / "config.yaml")
    assert cm.data["settings"]["download_posts"] is False
    assert cm.data["settings"]["posts_redownload_missing"] is False
    assert cm.data["settings"]["viewers_exact"] is False
    wp.apply_settings_mapping(cm, {"download_posts": True, "posts_redownload_missing": True,
                                   "viewers_exact": True})
    assert cm.data["settings"]["download_posts"] is True
    assert cm.data["settings"]["posts_redownload_missing"] is True
    assert cm.data["settings"]["viewers_exact"] is True
    wp.apply_settings_mapping(cm, {})
    assert cm.data["settings"]["download_posts"] is False
    assert cm.data["settings"]["posts_redownload_missing"] is False
    assert cm.data["settings"]["viewers_exact"] is False


def test_posts_loop_skips_paused_out_of_focus_and_override_false(tmp_path, monkeypatch):
    from types import SimpleNamespace

    models = [
        SimpleNamespace(key="chaturbate::paused", platform="Chaturbate", username="paused",
                        enabled=False, settings={}),
        SimpleNamespace(key="chaturbate::outside", platform="Chaturbate", username="outside",
                        enabled=True, settings={}),
        SimpleNamespace(key="chaturbate::focusoff", platform="Chaturbate", username="focusoff",
                        enabled=True, settings={"download_posts": False}),
        SimpleNamespace(key="chaturbate::focuson", platform="Chaturbate", username="focuson",
                        enabled=True, settings={}),
    ]

    class _Store:
        def reload_if_changed(self):
            pass

        def all(self):
            return models

    monkeypatch.setattr(posts.models_store, "get_store", lambda: _Store())
    monkeypatch.setattr(posts, "PostsState", lambda: PostsState(tmp_path / ".state.json"))
    config = SimpleNamespace(
        data={
            "settings": {"download_posts": True, "filename_template": "{model_username}-{platform}-{DateTime}"},
            "paths": {"output_dir": str(tmp_path / "rec"), "ffmpeg_path": "ffmpeg"},
        },
        reload=lambda: None,
    )
    session_mgr = SimpleNamespace(state=SimpleNamespace(
        focus_models={"chaturbate::focuson", "chaturbate::focusoff"},
    ))
    calls = []
    stop = asyncio.Event()

    async def fake_sync(_connectors, platform, username, key, *args, **kwargs):
        calls.append(key)
        stop.set()
        return {"ok": True, "photos": 0, "videos": 0, "avatar": False}

    monkeypatch.setattr(posts, "sync_model_posts", fake_sync)

    async def run():
        await posts.posts_loop(config, {}, session_mgr, stop, interval_sec=900,
                               initial_delay=0, poll_interval=0, pacing=0)

    asyncio.run(run())
    assert calls == ["chaturbate::focuson"]


class _JsonResp:
    def __init__(self, status: int, payload=None):
        self.status = status
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self.payload


def test_chaturbate_posts_limita_conjuntos_y_enlaces():
    calls = []

    class Conn:
        async def _api_get_json(self, url):
            return 200, {"photo_sets": [
                {"id": i, "photo_count": 1, "tokens": 0, "fan_club_only": False}
                for i in range(1, 41)
            ]}

        async def photo_video_links(self, set_id):
            calls.append(set_id)
            return [f"https://cdn.example/{set_id}/{j}.jpg" for j in range(60)]

    res = asyncio.run(posts._fetch_chaturbate(Conn(), "Modelo"))
    assert res["ok"] is True
    assert len(calls) == posts.MAX_CHATURBATE_SETS
    assert len(res["posts"]) == posts.MAX_CHATURBATE_SETS * posts.MAX_LINKS_PER_SET


def test_stripchat_posts_acota_la_paginacion(monkeypatch):
    async def fake_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(posts._HostThrottle, "wait", classmethod(fake_wait))
    album_calls = 0
    video_calls = 0

    class Session:
        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            nonlocal album_calls, video_calls
            if "/api/front/users/user-ids/" in url:
                return _JsonResp(200, {"id": 7})
            if url.endswith("/profile"):
                return _JsonResp(200, {"item": {}})
            if "/albums?" in url:
                album_calls += 1
                return _JsonResp(200, {"albums": [
                    {"id": None, "tokens": 0} for _ in range(posts.PAGE_SIZE)
                ]})
            if "/videos?" in url:
                video_calls += 1
                return _JsonResp(200, {"videos": [
                    {"id": i, "tokens": 1} for i in range(posts.PAGE_SIZE)
                ]})
            return _JsonResp(404, {})

    conn = SimpleNamespace(session=Session(), headers={})
    res = asyncio.run(posts._fetch_stripchat(conn, "Modelo"))
    assert res["ok"] is True
    assert album_calls == posts.MAX_STRIPCHAT_ALBUM_PAGES
    assert video_calls == posts.MAX_STRIPCHAT_VIDEO_PAGES


def test_fetch_stripchat_videos_pagina_por_total_items_y_acepta_gratis_con_min_fan_club_tier(monkeypatch):
    async def fake_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(posts._HostThrottle, "wait", classmethod(fake_wait))
    video_calls = []

    def paid_video(i):
        return {
            "id": i, "createdAt": "2026-12-20T15:20:54Z", "isDeleted": False,
            "title": f"Paid {i}", "cost": 555, "minFanClubTier": "tier3",
            "accessMode": "paidOrFanClub", "isHidden": False, "duration": 10,
            "coverUrl": f"https://videos.strpst.com/thumb/{i}.jpg",
        }

    target = {
        "id": 69291587, "createdAt": "2026-10-27T14:19:38Z", "isDeleted": False,
        "title": "spooky halloween", "cost": 0, "minFanClubTier": "tier1",
        "accessMode": "free", "isHidden": False, "duration": 19,
        "status": "ready", "isHls": False,
        "coverUrl": "https://videos.strpst.com/a/thumb.jpg",
        "videoUrl": "https://videos.strpst.com/a/hls/master.m3u8?md5=x&expires=1",
    }

    class Session:
        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            if "/api/front/users/user-ids/" in url:
                return _JsonResp(200, {"id": 195050155})
            if url.endswith("/profile"):
                return _JsonResp(200, {"item": {}})
            if "/albums?" in url:
                return _JsonResp(200, {"albums": [], "totalItems": 0})
            if "/videos?" in url:
                video_calls.append(url)
                if "offset=0" in url:
                    return _JsonResp(200, {"videos": [paid_video(i) for i in range(50)], "totalItems": 100})
                if "offset=50" in url:
                    return _JsonResp(200, {"videos": [paid_video(i) for i in range(50, 99)] + [target], "totalItems": 100})
            return _JsonResp(404, {})

    conn = SimpleNamespace(session=Session(), headers={})
    res = asyncio.run(posts._fetch_stripchat(conn, "bambi_lu"))
    assert res["ok"] is True
    assert len(video_calls) == 2
    assert [(p["id"], p["kind"], p["url"]) for p in res["posts"]] == [
        ("stripchat:video:69291587", "video", target["videoUrl"]),
    ]


def test_fetch_stripchat_videos_usa_video_url_source_y_descarta_no_publicados(monkeypatch):
    async def fake_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(posts._HostThrottle, "wait", classmethod(fake_wait))
    videos = [
        {"id": 1, "accessMode": "free", "cost": 0, "isDeleted": False, "isHidden": False,
         "status": "ready", "videoUrlSource": "https://videos.strpst.com/1/source.mp4"},
        {"id": 2, "accessMode": "free", "cost": 0, "isDeleted": True, "isHidden": False,
         "status": "ready", "videoUrl": "https://videos.strpst.com/2/a.mp4"},
        {"id": 3, "accessMode": "free", "cost": 0, "isDeleted": False, "isHidden": False,
         "status": "processing", "videoUrl": "https://videos.strpst.com/3/a.mp4"},
        {"id": 4, "accessMode": "free", "cost": 0, "isDeleted": False, "isHidden": False,
         "status": "ready", "minFanClubTier": "tier1", "videoUrl": "https://videos.strpst.com/4/a.mp4"},
        {"id": 5, "accessMode": "fanClub", "cost": 0, "minFanClubTier": "tier1",
         "isDeleted": False, "isHidden": False, "videoUrl": "https://videos.strpst.com/5/a.mp4"},
    ]

    class Session:
        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            if "/api/front/users/user-ids/" in url:
                return _JsonResp(200, {"id": 7})
            if url.endswith("/profile"):
                return _JsonResp(200, {"item": {}})
            if "/albums?" in url:
                return _JsonResp(200, {"albums": []})
            if "/videos?" in url:
                return _JsonResp(200, {"videos": videos, "totalItems": len(videos)})
            return _JsonResp(404, {})

    conn = SimpleNamespace(session=Session(), headers={})
    res = asyncio.run(posts._fetch_stripchat(conn, "Modelo"))
    assert res["ok"] is True
    assert [(p["id"], p["url"]) for p in res["posts"]] == [
        ("stripchat:video:1", "https://videos.strpst.com/1/source.mp4"),
        ("stripchat:video:4", "https://videos.strpst.com/4/a.mp4"),
    ]


@pytest.mark.parametrize(
    ("profile_fields", "expected"),
    [
        ({"avatarUpdatedAt": "2025-12-19T14:20:00Z", "createdAt": "2020-01-01T00:00:00Z"},
         datetime(2025, 12, 19, 14, 20, tzinfo=timezone.utc)),
        ({"createdAt": "2020-02-03T04:05:06Z", "updatedAt": "2021-01-01T00:00:00Z"},
         datetime(2020, 2, 3, 4, 5, 6, tzinfo=timezone.utc)),
        ({"updatedAt": "2021-01-01T00:00:00Z"},
         datetime(2021, 1, 1, tzinfo=timezone.utc)),
        ({}, None),
    ],
)
def test_stripchat_avatar_date_sale_del_perfil(monkeypatch, profile_fields, expected):
    async def fake_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(posts._HostThrottle, "wait", classmethod(fake_wait))
    profile_item = {"avatarUrlOriginal": "https://img.doppiocdn.com/avatar.jpg", **profile_fields}

    class Session:
        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            if "/api/front/users/user-ids/" in url:
                return _JsonResp(200, {"id": 7})
            if url.endswith("/profile"):
                return _JsonResp(200, {"item": profile_item})
            if "/albums?" in url:
                return _JsonResp(200, {"albums": []})
            if "/videos?" in url:
                return _JsonResp(200, {"videos": []})
            return _JsonResp(404, {})

    conn = SimpleNamespace(session=Session(), headers={})
    res = asyncio.run(posts._fetch_stripchat(conn, "Sexymaroc666"))
    assert res["ok"] is True
    assert res["avatar_url"] == "https://img.doppiocdn.com/avatar.jpg"
    assert res["avatar_date"] == expected


def test_sync_model_posts_propaga_ratelimited(tmp_path, monkeypatch):
    from platforms.base import RateLimited

    state = PostsState(tmp_path / ".state.json")
    settings = {"timezone_offset_hours": 0, "timezone_label": "+00_00",
                "filename_template": "{model_username}-{platform}-{DateTime}"}

    async def fake_fetch(*args, **kwargs):
        return {"ok": True, "avatar_url": "https://cdn/a.jpg", "posts": [
            {"id": "p1", "kind": "photo", "url": "https://cdn/p.jpg"},
        ]}

    async def limited_avatar(*args, **kwargs):
        raise RateLimited("429", retry_after=5)

    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    monkeypatch.setattr(posts, "_handle_avatar", limited_avatar)
    try:
        asyncio.run(posts.sync_model_posts(
            {"stripchat": SimpleNamespace()}, "Stripchat", "Modelo", "stripchat::modelo",
            {}, settings, tmp_path, state, "ffmpeg",
        ))
    except RateLimited:
        pass
    else:
        raise AssertionError("RateLimited de la foto no debe tragarse")

    async def ok_avatar(*args, **kwargs):
        return False

    async def limited_item(*args, **kwargs):
        raise RateLimited("429", retry_after=5)

    monkeypatch.setattr(posts, "_handle_avatar", ok_avatar)
    monkeypatch.setattr(posts, "_handle_post_item", limited_item)
    try:
        asyncio.run(posts.sync_model_posts(
            {"stripchat": SimpleNamespace()}, "Stripchat", "Modelo", "stripchat::modelo",
            {}, settings, tmp_path, state, "ffmpeg",
        ))
    except RateLimited:
        pass
    else:
        raise AssertionError("RateLimited de un post no debe tragarse")


def test_posts_loop_maneja_ratelimited_y_no_insiste_en_la_plataforma(tmp_path, monkeypatch):
    from platforms.base import RateLimited

    models = [
        SimpleNamespace(key="aaa", platform="Stripchat", username="uno",
                        enabled=True, settings={}),
        SimpleNamespace(key="zzz1", platform="Stripchat", username="dos",
                        enabled=True, settings={}),
        SimpleNamespace(key="zzz2", platform="Chaturbate", username="cb",
                        enabled=True, settings={}),
    ]

    class _Store:
        def reload_if_changed(self):
            pass

        def all(self):
            return models

    monkeypatch.setattr(posts.models_store, "get_store", lambda: _Store())
    monkeypatch.setattr(posts, "PostsState", lambda: PostsState(tmp_path / ".state.json"))
    config = SimpleNamespace(
        data={
            "settings": {"download_posts": True,
                         "filename_template": "{model_username}-{platform}-{DateTime}"},
            "paths": {"output_dir": str(tmp_path / "rec"), "ffmpeg_path": "ffmpeg"},
        },
        reload=lambda: None,
    )
    session_mgr = SimpleNamespace(state=SimpleNamespace(focus_models=set()))
    calls = []
    stop = asyncio.Event()

    async def fake_sync(_connectors, platform, username, key, *args, **kwargs):
        calls.append(key)
        if key == "aaa":
            raise RateLimited("429", retry_after=60)
        if key == "zzz2":
            stop.set()
        return {"ok": True, "photos": 0, "videos": 0, "avatar": False}

    monkeypatch.setattr(posts, "sync_model_posts", fake_sync)

    async def run():
        await asyncio.wait_for(posts.posts_loop(
            config, {}, session_mgr, stop, interval_sec=900,
            initial_delay=0, poll_interval=0, pacing=0,
        ), timeout=2.0)

    asyncio.run(run())
    assert calls == ["aaa", "zzz2"]


def test_sync_model_posts_guarda_el_estado_una_sola_vez(tmp_path, monkeypatch):
    async def fake_fetch(_conn, _platform, _username):
        return {
            "ok": True,
            "avatar_url": "https://cdn.example/a.jpg",
            "posts": [
                {"id": "p1", "kind": "photo", "url": "https://cdn.example/1.jpg"},
                {"id": "p2", "kind": "photo", "url": "https://cdn.example/2.jpg"},
                {"id": "v1", "kind": "video", "url": "https://cdn.example/3.mp4"},
            ],
        }

    async def fake_avatar(*_args, **_kwargs):
        return True

    async def fake_item(*_args, **_kwargs):
        return True

    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    monkeypatch.setattr(posts, "_handle_avatar", fake_avatar)
    monkeypatch.setattr(posts, "_handle_post_item", fake_item)
    state = PostsState(tmp_path / ".posts_state.json")
    saves = []
    real_save = state.save

    def counting_save():
        saves.append(1)
        real_save()

    state.save = counting_save
    summary = asyncio.run(posts.sync_model_posts(
        {}, "Chaturbate", "Model", "chaturbate::model", {},
        {"download_posts": True, "filename_template": "{model_username}-{platform}-{DateTime}"},
        tmp_path, state,
    ))
    assert summary["photos"] == 2 and summary["videos"] == 1 and summary["avatar"] is True
    assert len(saves) == 1
    assert state.model_entry("chaturbate::model")["last_scan"] > 0


def test_sync_model_posts_ratelimited_no_marca_escaneo_ni_enmascara_si_falla_save(tmp_path, monkeypatch):
    from platforms.base import RateLimited

    state = PostsState(tmp_path / ".state.json")
    settings = {"timezone_offset_hours": 0, "timezone_label": "+00_00",
                "filename_template": "{model_username}-{platform}-{DateTime}"}

    async def fake_fetch(*args, **kwargs):
        return {"ok": True, "avatar_url": "https://cdn/a.jpg", "posts": []}

    async def limited_avatar(*args, **kwargs):
        raise RateLimited("429", retry_after=5)

    saves = []

    def broken_save():
        saves.append(1)
        raise OSError("disk full")

    state.save = broken_save
    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    monkeypatch.setattr(posts, "_handle_avatar", limited_avatar)

    with pytest.raises(RateLimited):
        asyncio.run(posts.sync_model_posts(
            {"stripchat": SimpleNamespace()}, "Stripchat", "Modelo", "stripchat::modelo",
            {}, settings, tmp_path, state, "ffmpeg",
        ))

    assert saves == []
    assert state.model_entry("stripchat::modelo")["last_scan"] == 0.0


def test_sync_model_posts_cancelacion_no_marca_escaneo_ni_enmascara_si_falla_save(tmp_path, monkeypatch):
    state = PostsState(tmp_path / ".state.json")
    settings = {"timezone_offset_hours": 0, "timezone_label": "+00_00",
                "filename_template": "{model_username}-{platform}-{DateTime}"}

    async def fake_fetch(*args, **kwargs):
        return {"ok": True, "avatar_url": "", "posts": [
            {"id": "p1", "kind": "photo", "url": "https://cdn/p.jpg"},
        ]}

    async def cancelled_item(*args, **kwargs):
        raise asyncio.CancelledError()

    saves = []

    def broken_save():
        saves.append(1)
        raise OSError("disk full")

    state.save = broken_save
    monkeypatch.setattr(posts, "fetch_model_posts", fake_fetch)
    monkeypatch.setattr(posts, "_handle_post_item", cancelled_item)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(posts.sync_model_posts(
            {"stripchat": SimpleNamespace()}, "Stripchat", "Modelo", "stripchat::modelo",
            {}, settings, tmp_path, state, "ffmpeg",
        ))

    assert saves == []
    assert state.model_entry("stripchat::modelo")["last_scan"] == 0.0
