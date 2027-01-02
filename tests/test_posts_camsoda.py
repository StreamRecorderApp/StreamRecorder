"""Posts de CamSoda: page state, detalles gratis y descarga con navegador."""
import asyncio
from datetime import datetime, timezone
import json

import pytest

from core import posts
from platforms.camsoda import _preloaded_state

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 32 + b"\xff\xd9"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"x" * 32


@pytest.fixture(autouse=True)
def _fake_network(monkeypatch):
    async def fake_safe(url: str) -> bool:
        return str(url).startswith("https://")

    async def no_wait(cls, host, min_interval, priority=0):
        pass

    monkeypatch.setattr(posts, "safe_remote_url", fake_safe)
    monkeypatch.setattr(posts._HostThrottle, "wait", classmethod(no_wait))
    posts._HostThrottle._state.clear()
    yield
    posts._HostThrottle._state.clear()


def _page(state: dict, escape: bool = True) -> str:
    payload = json.dumps(state, ensure_ascii=False).replace("/", "\\/")
    if escape:
        payload = (
            payload.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )
    return (
        '<html><body><script id="__PRELOADED_STATE__" type="application/json">'
        f"{payload}</script></body></html>"
    )


class _BrowserResponse:
    def __init__(self, url: str, status: int = 200, body: bytes | str = b"",
                 content_type: str = "text/html"):
        self.status_code = status
        self.url = url
        self.content = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.headers = {"content-type": content_type} if content_type else {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def read(self):
        return self.content


class _FakeBrowser:
    def __init__(self, pages: dict[str, _BrowserResponse]):
        self.pages = pages
        self.calls: list[str] = []

    async def get(self, url, **kwargs):
        self.calls.append(url)
        if url not in self.pages:
            raise AssertionError(f"petición inesperada: {url}")
        resp = self.pages[url]
        resp._sr_final_url = url
        return resp


class _NoAiohttpSession:
    def get(self, *args, **kwargs):
        raise AssertionError("CamSoda debe descargar los medios con el cliente de navegador")


class _FakeConn:
    media_needs_browser_tls = True
    headers = {"User-Agent": "Mozilla/5.0"}

    def __init__(self, browser):
        self._browser_session = browser
        self.session = _NoAiohttpSession()

    def _browser(self, required: bool = False):
        assert required is True
        return self._browser_session

    async def _wait_host(self, host: str) -> None:
        pass


PROFILE_URL = "https://www.camsoda.com/es/Modelo"
ALBUM_URL = "https://www.camsoda.com/es/Modelo/media/album-gratis/101"
VIDEO_URL = "https://www.camsoda.com/es/Modelo/media/video-gratis/102"
PREVIEW_URL = "https://www.camsoda.com/es/Modelo/media/album-preview/106"
PHOTO_1 = "https://secure-media.livemediahost.com/media/user/pictures/101/101_1.jpg?secure=a"
PHOTO_2 = "https://secure-media.livemediahost.com/media/user/pictures/101/101_2.jpg?secure=b"
VIDEO_MP4 = "https://vodedge1-a.livemediahost.com/media/user/videos/102/102.mp4?token=abc"
VIDEO_HLS = "https://vodedge1-a.livemediahost.com/media/user/videos/102/102.m3u8?token=abc"
AVATAR = "https://avatars.livemediahost.com/media/avatars/s/a/r/Modelo-50.jpg?cb=1"


def _fixtures() -> dict[str, _BrowserResponse]:
    room = {
        "username": "Modelo",
        "user": {
            "avatarUrl": AVATAR,
            "profilePictureThumbUrl": "https://avatars.livemediahost.com/fallback.jpg",
            "createdAt": "2025-05-06T07:08:09Z",
        },
        "userMediaList": [
            {
                "id": 101, "type_name": "pictures", "is_video": False,
                "status": "approved", "token_price": 0, "fanclub_access_level": None,
                "item_count": 2, "created_at": "2026-12-01 10:20:30",
                "created_at_iso8601": "2026-12-01T10:20:30Z", "slug": "album-gratis",
                "name": "Album gratis",
            },
            {
                "id": 102, "type_name": "videos", "is_video": True,
                "status": "approved", "token_price": 0, "fanclub_access_level": None,
                "item_count": 1, "created_at": "2026-12-02 11:22:33",
                "created_at_iso8601": "2026-12-02T11:22:33Z", "slug": "video-gratis",
                "name": "Video gratis",
            },
            {
                "id": 103, "type_name": "pictures", "is_video": False,
                "status": "approved", "token_price": 20, "fanclub_access_level": None,
                "item_count": 1, "created_at_iso8601": "2026-12-03T12:00:00Z",
                "slug": "album-pago",
            },
            {
                "id": 104, "type_name": "videos", "is_video": True,
                "status": "approved", "token_price": 0, "fanclub_access_level": "supporter",
                "item_count": 1, "created_at_iso8601": "2026-12-04T12:00:00Z",
                "slug": "video-fanclub",
            },
            {
                "id": 106, "type_name": "pictures", "is_video": False,
                "status": "approved", "token_price": 0, "fanclub_access_level": None,
                "item_count": 1, "created_at_iso8601": "2026-12-05T12:00:00Z",
                "slug": "album-preview",
            },
            {
                "id": 107, "type_name": "videos", "is_video": True,
                "status": "pending", "token_price": 0, "fanclub_access_level": None,
                "item_count": 1, "created_at_iso8601": "2026-12-06T12:00:00Z",
                "slug": "video-pendiente",
            },
        ],
        "userMediaTopList": [{"id": 999, "type_name": "videos", "is_video": True,
                              "status": "approved", "token_price": 0,
                              "fanclub_access_level": None, "slug": "top"}],
    }
    pages = {
        PROFILE_URL: _BrowserResponse(PROFILE_URL, body=_page({
            "chatRoom": {"roomByUsername": {"Modelo": room}},
        })),
        ALBUM_URL: _BrowserResponse(ALBUM_URL, body=_page({
            "mediaItemPage": {"media": {
                "id": 101, "access_type": "free",
                "items": [
                    {"id": 201, "url": PHOTO_1},
                    {"id": 202, "url": PHOTO_2},
                ],
            }},
        })),
        VIDEO_URL: _BrowserResponse(VIDEO_URL, body=_page({
            "mediaItemPage": {"media": {
                "id": 102, "access_type": "free",
                "items": [
                    {"id": 301, "url": VIDEO_MP4, "hls_url": VIDEO_HLS},
                ],
            }},
        })),
        PREVIEW_URL: _BrowserResponse(PREVIEW_URL, body=_page({
            "mediaItemPage": {"media": {
                "id": 106, "access_type": "preview", "items": [],
            }},
        })),
        AVATAR: _BrowserResponse(AVATAR, body=JPEG, content_type="image/jpeg"),
        PHOTO_1: _BrowserResponse(PHOTO_1, body=JPEG, content_type="image/jpeg"),
        PHOTO_2: _BrowserResponse(PHOTO_2, body=JPEG, content_type="image/jpeg"),
        VIDEO_MP4: _BrowserResponse(VIDEO_MP4, body=MP4, content_type="video/mp4"),
    }
    return pages


def test_preloaded_state_desescapa_entidades_html():
    state = {"chatRoom": {"roomByUsername": {"Modelo": {"mode": "public"}}}}
    html = _page(state, escape=True)
    assert "&quot;" in html
    parsed = _preloaded_state(html)
    assert parsed == state


def test_preloaded_state_conserva_entidades_en_json_ya_valido():
    state = {"value": "literal &quot; inside json"}
    html = (
        '<script id="__PRELOADED_STATE__" type="application/json">'
        f"{json.dumps(state)}</script>"
    )
    assert _preloaded_state(html) == state


def test_camsoda_descarta_token_price_invalido():
    assert posts._camsoda_entry_free({
        "status": "approved", "token_price": "abc", "fanclub_access_level": None,
    }) is False


def test_browser_media_no_se_activa_para_chaturbate():
    class ChatConn:
        name = "Chaturbate"
        media_needs_browser_tls = True

        def _browser(self, required: bool = False):
            return object()

    assert posts._browser_for_media(ChatConn()) is None


def test_fetch_camsoda_devuelve_solo_gratis_con_urls_y_fechas():
    browser = _FakeBrowser(_fixtures())
    conn = _FakeConn(browser)
    res = asyncio.run(posts._fetch_camsoda(conn, "Modelo"))
    assert res["ok"] is True
    assert res["avatar_url"] == AVATAR
    assert res["avatar_date"] == datetime(2025, 5, 6, 7, 8, 9, tzinfo=timezone.utc)
    assert [(p["id"], p["kind"], p["url"]) for p in res["posts"]] == [
        ("camsoda:item:201", "photo", PHOTO_1),
        ("camsoda:item:202", "photo", PHOTO_2),
        ("camsoda:video:102", "video", VIDEO_MP4),
    ]
    by_id = {p["id"]: p for p in res["posts"]}
    assert by_id["camsoda:item:201"]["created_at"] == datetime(
        2026, 12, 1, 10, 20, 30, tzinfo=timezone.utc)
    assert by_id["camsoda:video:102"]["created_at"] == datetime(
        2026, 12, 2, 11, 22, 33, tzinfo=timezone.utc)
    assert all(p["referer"].startswith("https://www.camsoda.com/es/Modelo/media/")
               for p in res["posts"])
    # No se piden paginas de detalle de entradas de pago, de fanclub ni pendientes.
    assert browser.calls == [PROFILE_URL, ALBUM_URL, VIDEO_URL, PREVIEW_URL]


def test_fetch_camsoda_redireccion_privada_es_bloqueo_de_seguridad():
    pages = _fixtures()
    resp = _BrowserResponse(PROFILE_URL, status=302)
    resp.headers = {"Location": "http://127.0.0.1/secret"}
    pages[PROFILE_URL] = resp
    browser = _FakeBrowser(pages)
    res = asyncio.run(posts._fetch_camsoda(_FakeConn(browser), "Modelo"))
    assert res["ok"] is False
    assert res.get("security_blocked") is True
    assert "seguridad" in res["msg"].lower()
    assert browser.calls == [PROFILE_URL]


def test_fetch_camsoda_reintenta_album_con_registros_incompletos(tmp_path):
    browser = _FakeBrowser(_fixtures())
    state = posts.PostsState(tmp_path / ".posts_state.json")
    state.set_item("camsoda::modelo", "camsoda:item:201", {
        "path": "Modelo/Posts/Images/a.jpg", "kind": "photo",
        "url": PHOTO_1, "group": "101",
    })
    res = asyncio.run(posts._fetch_camsoda(
        _FakeConn(browser), "Modelo",
        state=state, key="camsoda::modelo", skip_known=True,
    ))
    assert res["ok"] is True
    assert ALBUM_URL in browser.calls
    assert {p["id"] for p in res["posts"]} >= {"camsoda:item:201", "camsoda:item:202"}


def test_fetch_camsoda_con_redescarga_no_repite_detalles_completos(tmp_path):
    browser = _FakeBrowser(_fixtures())
    state = posts.PostsState(tmp_path / ".posts_state.json")
    records = [
        ("camsoda:item:201", "photo", PHOTO_1, "101", "photo1.jpg"),
        ("camsoda:item:202", "photo", PHOTO_2, "101", "photo2.jpg"),
        ("camsoda:video:102", "video", VIDEO_MP4, "102", "video.mp4"),
    ]
    for item_id, kind, url, group, filename in records:
        rel = f"Modelo/Posts/{kind}/{filename}"
        state.set_item("camsoda::modelo", item_id, {
            "path": rel, "kind": kind, "url": url, "group": group,
        })
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
    res = asyncio.run(posts._fetch_camsoda(
        _FakeConn(browser), "Modelo",
        state=state, key="camsoda::modelo", skip_known=True,
        output_dir=tmp_path, redownload=True,
    ))
    assert res["ok"] is True
    assert ALBUM_URL not in browser.calls and VIDEO_URL not in browser.calls


def test_fetch_camsoda_limita_paginas_de_detalle():
    pages = _fixtures()
    base_room = {
        "user": {"createdAt": "2025-05-06T07:08:09Z"},
        "userMediaList": [
            {
                "id": 1000 + i, "type_name": "pictures", "is_video": False,
                "status": "approved", "token_price": 0, "fanclub_access_level": None,
                "item_count": 1, "created_at_iso8601": "2026-12-01T10:20:30Z",
                "slug": f"album-{i}",
            }
            for i in range(posts.MAX_CAMSODA_DETAIL_PAGES + 5)
        ],
    }
    pages[PROFILE_URL] = _BrowserResponse(PROFILE_URL, body=_page({
        "chatRoom": {"roomByUsername": {"Modelo": base_room}},
    }))
    for i in range(posts.MAX_CAMSODA_DETAIL_PAGES + 5):
        url = f"https://www.camsoda.com/es/Modelo/media/album-{i}/{1000 + i}"
        pages[url] = _BrowserResponse(url, body=_page({
            "mediaItemPage": {"media": {"access_type": "free", "items": [
                {"id": 5000 + i, "url": f"https://secure-media.livemediahost.com/p/{i}.jpg"},
            ]}},
        }))
    browser = _FakeBrowser(pages)
    res = asyncio.run(posts._fetch_camsoda(_FakeConn(browser), "Modelo"))
    assert res["ok"] is True
    assert len(res["posts"]) == posts.MAX_CAMSODA_DETAIL_PAGES
    detail_calls = [u for u in browser.calls if "/media/" in u]
    assert len(detail_calls) == posts.MAX_CAMSODA_DETAIL_PAGES


def test_sync_model_posts_camsoda_guarda_ficheros_fechas_y_no_repite_detalle(tmp_path):
    browser = _FakeBrowser(_fixtures())
    conn = _FakeConn(browser)
    output = tmp_path / "recordings"
    state = posts.PostsState(tmp_path / ".posts_state.json")
    settings = {
        "timezone_offset_hours": 0, "timezone_label": "+00_00",
        "filename_template": "{model_username}-{platform}-{DateTime}",
        "download_posts": True, "posts_redownload_missing": False,
    }

    async def run():
        return await posts.sync_model_posts(
            {"camsoda": conn}, "camsoda", "Modelo", "camsoda::modelo",
            {}, settings, output, state, "ffmpeg",
        )

    first = asyncio.run(run())
    assert first["ok"] is True
    assert (first["photos"], first["videos"], first["avatar"]) == (2, 1, True)
    dirs = posts.post_dirs(output, "Modelo")
    images = sorted(p.name for p in dirs["image"].iterdir())
    videos = [p.name for p in dirs["video"].iterdir()]
    avatars = [p.name for p in dirs["avatar"].iterdir()]
    assert images == [
        "Modelo-CamSoda-2026-12-01T10_20_30+00_00-2.jpg",
        "Modelo-CamSoda-2026-12-01T10_20_30+00_00.jpg",
    ]
    assert videos == ["Modelo-CamSoda-2026-12-02T11_22_33+00_00.mp4"]
    assert avatars == ["Modelo-CamSoda-2025-05-06T07_08_09+00_00.jpg"]
    assert state.item("camsoda::modelo", "camsoda:item:201") is not None
    assert state.item("camsoda::modelo", "camsoda:item:202") is not None
    assert state.item("camsoda::modelo", "camsoda:video:102") is not None
    assert state.avatar("camsoda::modelo")["url"] == AVATAR

    browser.calls.clear()
    second = asyncio.run(run())
    assert second["ok"] is True
    assert (second["photos"], second["videos"], second["avatar"]) == (0, 0, False)
    assert ALBUM_URL not in browser.calls and VIDEO_URL not in browser.calls
