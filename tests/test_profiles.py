from pathlib import Path
from urllib.parse import urlsplit

import pytest

from core import profiles
from core.profiles import _extras, _image_mime_bytes, _key, _links, _plain


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(profiles, "safe_remote_url", fake_safe)


def test_plain_html_to_text():
    assert _plain("<p>Hola <b>mundo</b></p>") == "Hola mundo"
    assert _plain("linea1<br>linea2") == "linea1\nlinea2"
    assert _plain("&amp; &lt;fin&gt;") == "& <fin>"
    assert _plain(None) == ""


def test_plain_limits_length():
    assert len(_plain("x" * 500, limit=10)) == 10


def test_image_mime_by_signature():
    assert _image_mime_bytes(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert _image_mime_bytes(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert _image_mime_bytes(b"GIF89a") == "image/gif"
    assert _image_mime_bytes(b"RIFF\x00\x00\x00\x00WEBP") == "image/webp"
    assert _image_mime_bytes(b"no es una imagen") == ""


def test_image_complete_detects_a_truncated_jpeg():
    from core.profiles import _image_complete
    good = b"\xff\xd8\xff\xe0" + b"x" * 20 + b"\xff\xd9"
    assert _image_complete(good)
    assert not _image_complete(good[:-2])


def test_page_avatar_prefers_twitter_and_skips_logo():
    from core.profiles import _page_avatar
    html = '<meta name="twitter:image" content="https://cdn.example/real.jpg">'
    assert _page_avatar(html) == "https://cdn.example/real.jpg"
    html = '<meta property="og:image" content="https://web2.static.mmcdn.com/images/logo-og.png" />'
    assert _page_avatar(html) == ""
    assert _page_avatar("") == ""


def test_avatar_is_generic(tmp_path, monkeypatch):
    import hashlib
    from core import profiles
    monkeypatch.setattr(profiles, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(profiles, "_GENERIC_AVATAR_SHA256",
                        {hashlib.sha256(b"generic").hexdigest()})
    _, ip = profiles._paths("chaturbate", "Modelo")
    ip.write_bytes(b"generic")
    assert profiles.avatar_is_generic("chaturbate", "Modelo") is True
    ip.write_bytes(b"real")
    assert profiles.avatar_is_generic("chaturbate", "Modelo") is False
    assert profiles.avatar_is_generic("chaturbate", "Otra") is False


def test_ensure_avatar_refreshes_a_generic_photo(tmp_path, monkeypatch):
    import asyncio
    from core import profiles
    calls = []

    async def fake_profile(connectors, platform, user, online=False, refresh=False):
        calls.append((platform, user, refresh))
        return {"ok": True, "avatar_url": "https://cdn.example/real.jpg"}

    async def fake_download(conn, url, dest):
        Path(dest).write_bytes(b"real")
        states["generic"] = False

    states = {"generic": True}

    def fake_avatar_file(platform, user):
        p = tmp_path / f"{platform}__{user}.img"
        return p if p.exists() else None

    monkeypatch.setattr(profiles, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(profiles, "get_profile", fake_profile)
    monkeypatch.setattr(profiles, "_download_avatar", fake_download)
    monkeypatch.setattr(profiles, "avatar_file", fake_avatar_file)
    monkeypatch.setattr(profiles, "avatar_is_generic", lambda platform, user: states["generic"])
    (tmp_path / "chaturbate__Modelo.img").write_bytes(b"generic")

    assert asyncio.run(profiles.ensure_avatar({"chaturbate": object()}, "chaturbate", "Modelo")) is True
    assert calls == [("chaturbate", "Modelo", True)]  # se fuerza la descarga
    states["generic"] = False
    assert asyncio.run(profiles.ensure_avatar({"chaturbate": object()}, "chaturbate", "Modelo")) is True
    assert len(calls) == 1  # con foto real ya no se pide el perfil


def test_cache_key_is_lowercase():
    assert _key("Chaturbate", "User.Name") == "chaturbate__user.name"

def test_links_from_bio_text():
    text = '<p>sígueme en https://twitter.com/modelo y en https://www.instagram.com/modelo/.</p>'
    assert _links(text, None) == ["https://twitter.com/modelo", "https://www.instagram.com/modelo/"]
    assert _links("sin enlaces") == []
    # sin repetir y con tope
    many = " ".join(f"https://x.com/{i}" for i in range(20))
    assert len(_links(many)) == 10


def test_extras_skip_empty_values():
    out = _extras(("gender", "Female"), ("hair", None), ("body", "  "))
    assert out == [{"key": "gender", "value": "Female"}]


def test_extras_keeps_long_public_lists():
    out = _extras(("public_activities", "x" * 400))
    assert len(out[0]["value"]) == 400


def test_parse_chaturbate_public_fields_and_safe_media():
    from core.profiles import _parse_chaturbate

    raw = {
        "about_me": "<p>Hola</p>",
        "languages": "Spanish, English",
        "interested_in": ["Mujeres", "Parejas"],
        "body_type": "Delgada",
        "sex": "female",
        "subgender": "trans",
        "body_decorations": "Tatuajes",
        "smoke_drink": "No",
        "follower_count": 1234,
        "display_age": 28,
        "location": "Madrid",
        "last_broadcast": "2026-12-19T10:00:00",
        "room_status": "public",
        "real_name": "Nombre Real",
        "display_birthday": "1998-01-01",
        "social_medias": [{"url": "https://x.com/modelo"}],
        "wish_list": "Lista https://amzn.to/abc",
        "performer_has_fanclub": True,
        "fan_club_cost": 99,
        "photo_sets": [
            {"name": "Gratis", "cover_url": "https://cdn.example/g.jpg", "photo_count": 3},
            {"name": "Pago", "cover_url": "https://cdn.example/p.jpg", "tokens": 20},
            {"name": "Club", "cover_url": "https://cdn.example/c.jpg", "fan_club_only": True},
            {"name": "Vídeo", "cover_url": "https://cdn.example/v.jpg", "is_video": True, "num_videos": 2, "tokens": 0},
        ],
    }
    p = _parse_chaturbate(raw, "Modelo")
    assert p["ok"] is True
    assert p["about"] == "Hola"
    assert p["languages"] == ["Spanish", "English"]
    assert p["followers"] == 1234 and p["age"] == 28
    assert p["is_live"] is True
    assert "https://x.com/modelo" in p["links"]
    assert "https://amzn.to/abc" in p["links"]
    extra = {x["key"]: x["value"] for x in p["extra"]}
    assert extra["gender"] == "female"
    assert extra["fanclub"] == "Sí (99 tokens)"
    assert extra["room_status"] == "En público"
    assert p["real_name"] == "Nombre Real"
    assert p["birth_date"] == "1998-01-01"
    media = p["_media_sources"]
    assert [m["title"] for m in media] == ["Gratis (3)", "Vídeo (2)"]
    assert media[0]["kind"] == "photo" and media[1]["kind"] == "video"


def test_parse_amateur_cache_show_fields():
    from core.profiles import _parse_amateur
    d = {
        "online": False,
        "topic": {"text": "hola"},
        "user": {"username": "Kristel18", "genre": {"type": "W"}, "age": ["23"]},
        "avatar": {"big": "https://www.amateur.tv/a/big.jpg",
                   "small": "https://www.amateur.tv/a/small.jpg"},
        "aboutMe": "<p>Bienvenido</p>",
        "languages": "SPANISH",
        "followersNumber": 39343,
        "interestedIn": ["WOMANS"],
        "likeTags": ["cute", "tattoos"],
        "country": "España",
        "region": "Provincia de La Rioja",
        "isVerified": True,
    }
    p = _parse_amateur(d, "Kristel18")
    assert p["ok"] is True
    assert p["avatar_url"] == "https://www.amateur.tv/a/big.jpg"
    assert p["display_name"] == "Kristel18"
    assert p["about"] == "Bienvenido"
    assert p["languages"] == ["español"]
    assert p["followers"] == 39343
    assert p["age"] == 23
    assert p["location"] == "Provincia de La Rioja, España"
    assert p["status_text"] == "hola"
    assert p["is_live"] is False
    assert "cute" in p["interests"] and "tattoos" in p["interests"]
    assert {x["key"]: x["value"] for x in p["extra"]}["gender"] == "Mujer"


def test_parse_amateur_minimal_offline_is_not_found():
    from core.profiles import _parse_amateur
    p = _parse_amateur({"status": "offline", "restrictionCode": None}, "Kristel18")
    assert p["ok"] is False


def test_parse_stripchat_public_fields_and_birth_date():
    from core.profiles import _parse_stripchat

    state = {"viewCam": {
        "topic": "Bailando",
        "lastTagsAliases": ["español", "bailar"],
        "model": {
            "name": "Modelo", "username": "Modelo", "age": 25, "isAgeHidden": False,
            "description": "Hola https://instagram.com/modelo",
            "languages": ["es", "en"], "interests": ["role-play", "dance"],
            "country": "ES", "city": "Valencia",
            "favoritedCount": 555, "isLive": True, "isHd": True,
            "gender": "female", "broadcastGender": "female", "interestedIn": ["male", "female"],
            "bodyType": "slim", "hairColor": "brunette", "eyeColor": "brown",
            "ethnicity": "white", "subculture": "goth", "specifics": ["tattoos"],
            "publicActivities": ["dance"], "privateActivities": ["roleplay"],
            "exclusivePrivateActivities": ["custom"],
            "ratingPrivate": 4.85, "ratingPrivateUsers": 120,
            "privateRate": 12, "privateMinimum": 60,
            "p2pRate": 8, "spyRate": 6, "groupRate": 10, "ticketRate": 20,
            "isStudio": True, "isPornStar": True,
            "birthDate": "2001-02-03", "realName": "Nombre",
            "previewUrl": "https://img.example/preview.jpg",
            "amazonWishlist": "https://amzn.to/list",
        },
        "galleryPage": {},
    }}
    p = _parse_stripchat(state, "modelo")
    assert p["ok"] is True
    assert p["display_name"] == "Modelo" and p["age"] == 25
    assert p["status_text"] == "Bailando"
    assert p["languages"] == ["español", "inglés"]
    assert p["interests"] == ["role play", "dance"]
    assert p["location"] == "Valencia, ES"
    assert p["is_live"] is True
    extra = {x["key"]: x["value"] for x in p["extra"]}
    assert extra["tags"] == "español, bailar"
    assert extra["rating"] == "4.85/5 (120)"
    assert extra["private_rate"] == "12 tks/min (mín. 60)"
    assert "P2P 8 tks/min" in extra["other_rates"] and "Spy 6 tks/min" in extra["other_rates"]
    assert extra["camera"] == "HD, Studio"
    assert extra["gender"] == "Female" and "broadcast_type" not in extra
    assert extra["pornstar"] == "Sí"
    assert p["real_name"] == "Nombre"
    assert p["birth_date"] == "2001-02-03"
    # La vista previa de la cámara no es un post de la galería: no se sirve como media.
    assert p["_media_sources"] == []
    # edad oculta
    state["viewCam"]["model"]["isAgeHidden"] = True
    assert _parse_stripchat(state, "modelo")["age"] is None


def test_parse_stripchat_media_desde_videos_publicos_con_enlace_al_post():
    from core.profiles import _parse_stripchat

    state = {
        "viewCam": {"model": {
            "name": "Modelo", "username": "Modelo", "id": 7,
            "previewUrl": "https://static-proxy.strpst.com/previews/old-full",
        }},
        "videos": {"videos": {"7": [
            {"id": 69291587, "title": "spooky halloween", "accessMode": "free",
             "cost": 0, "minFanClubTier": "tier1", "isDeleted": False, "isHidden": False,
             "status": "ready", "coverUrl": "https://videos.strpst.com/a/thumb.jpg",
             "videoUrl": "https://videos.strpst.com/a/hls/master.m3u8"},
            {"id": 10, "title": "de pago", "accessMode": "paidOrFanClub", "cost": 555,
             "minFanClubTier": "tier3", "coverUrl": "https://videos.strpst.com/b/thumb.jpg"},
            {"id": 11, "title": "borrado", "accessMode": "free", "cost": 0,
             "isDeleted": True, "coverUrl": "https://videos.strpst.com/c/thumb.jpg"},
            {"id": 12, "title": "fan club", "accessMode": "fanClub", "cost": 0,
             "minFanClubTier": "tier1", "coverUrl": "https://videos.strpst.com/d/thumb.jpg"},
        ]}},
    }
    p = _parse_stripchat(state, "modelo")
    assert p["ok"] is True
    media = p["_media_sources"]
    assert len(media) == 1
    assert media[0]["kind"] == "video"
    assert media[0]["title"] == "spooky halloween"
    assert media[0]["url"] == "https://videos.strpst.com/a/thumb.jpg"
    assert media[0]["source"] == "https://stripchat.com/Modelo/videos/69291587"
    assert all("preview" not in m["url"] for m in media)


def test_profile_media_file_solo_sirve_ids_del_perfil_actual(tmp_path, monkeypatch):
    import json
    import time
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")
    pr.CACHE_DIR.mkdir(parents=True)
    d = pr._media_dir("stripchat", "sexymaroc666")
    d.mkdir(parents=True)
    current = "a1b2c3d4e5f60718"
    old = "168d45b08b0c7116"
    (d / f"{current}.img").write_bytes(b"\xff\xd8\xff\xe0" + b"x" * 10 + b"\xff\xd9")
    (d / f"{old}.img").write_bytes(b"\xff\xd8\xff\xe0" + b"y" * 10 + b"\xff\xd9")
    jp, _ = pr._paths("stripchat", "sexymaroc666")
    jp.write_text(json.dumps({
        "ok": True, "schema": pr.PROFILE_SCHEMA, "fetched_at": time.time(),
        "media": [{"id": current, "kind": "photo", "title": "Foto",
                   "source": "https://stripchat.com/sexymaroc666"}],
    }), encoding="utf-8")
    pr._invalidate_profile_cache(jp)
    assert pr.profile_media_file("stripchat", "sexymaroc666", current) == d / f"{current}.img"
    assert pr.profile_media_file("stripchat", "sexymaroc666", old) is None
    assert pr.profile_media_file("stripchat", "sexymaroc666", current, video=True) is None
    # Una versión de perfil anterior no sirve su galería antigua.
    jp.write_text(json.dumps({
        "ok": True, "schema": pr.PROFILE_SCHEMA - 1, "fetched_at": time.time(),
        "media": [{"id": current, "kind": "photo", "title": "Foto"}],
    }), encoding="utf-8")
    pr._invalidate_profile_cache(jp)
    assert pr.profile_media_file("stripchat", "sexymaroc666", current) is None


def test_api_profile_media_no_sirve_cache_fuera_del_perfil(tmp_path, monkeypatch):
    import asyncio
    import json
    import time
    from aiohttp.test_utils import TestClient, TestServer
    import web_panel as wp
    from core import auth, profiles as pr
    from core.config_manager import ConfigManager
    from core.session_manager import SessionManager

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(auth, "_TOKEN", "")
    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")
    pr.CACHE_DIR.mkdir(parents=True)
    d = pr._media_dir("stripchat", "sexymaroc666")
    d.mkdir(parents=True)
    current = "a1b2c3d4e5f60718"
    old = "168d45b08b0c7116"
    (d / f"{current}.img").write_bytes(b"\xff\xd8\xff\xe0" + b"x" * 10 + b"\xff\xd9")
    (d / f"{old}.img").write_bytes(b"\xff\xd8\xff\xe0" + b"y" * 10 + b"\xff\xd9")
    jp, _ = pr._paths("stripchat", "sexymaroc666")
    jp.write_text(json.dumps({
        "ok": True, "schema": pr.PROFILE_SCHEMA, "fetched_at": time.time(),
        "media": [{"id": current, "kind": "photo", "title": "Foto",
                   "source": "https://stripchat.com/sexymaroc666"}],
    }), encoding="utf-8")
    pr._invalidate_profile_cache(jp)
    cfg = ConfigManager(tmp_path / "config.yaml")
    mgr = SessionManager(asyncio.Queue())
    token = auth.load_or_create(cfg)
    headers = {"X-SR-Token": token}

    async def run():
        app = wp.create_web_app(cfg, mgr, asyncio.Queue())
        async with TestClient(TestServer(app)) as client:
            good = await client.get(
                f"/api/profile/media?model=stripchat::sexymaroc666&user=sexymaroc666&id={current}",
                headers=headers,
            )
            body = await good.read()
            bad = await client.get(
                f"/api/profile/media?model=stripchat::sexymaroc666&user=sexymaroc666&id={old}",
                headers=headers,
            )
            return good.status, body, bad.status

    status, body, bad_status = asyncio.run(run())
    assert status == 200 and body.startswith(b"\xff\xd8\xff")
    assert bad_status == 404


def test_modelview_media_usa_version_de_perfil_en_url():
    src = Path(__file__).resolve().parent.parent.joinpath(
        "app/src/lib/views/ModelView.svelte"
    ).read_text(encoding="utf-8")
    line = next(l for l in src.splitlines() if "const mediaSrc" in l)
    assert "prof" in line and "fetched_at" in line
    assert "mediaOpen.source" in src


def test_parse_amateur_from_meta_tags():
    from core.profiles import _parse_amateur

    html = (
        '<meta property="og:title" content="Modelo Bella - AmateurTV">'
        '<meta property="og:image" content="https://cdn.example/av.jpg">'
        '<meta property="profile:gender" content="female">'
        '<meta property="profile:username" content="modelo">'
    )
    p = _parse_amateur({}, "modelo", html)
    assert p["ok"] is True
    assert p["avatar_url"] == "https://cdn.example/av.jpg"
    assert p["display_name"] == "Modelo Bella"
    assert p["is_live"] is False
    assert "AmateurTV no encuentra" in _parse_amateur({}, "modelo", "")["msg"]
    full = _parse_amateur({
        "status": "online", "isPublic": True, "name": "Modelo", "age": 30,
        "realName": "Nombre Amateur", "birthDate": "1995-06-15",
        "aboutMe": "Hola <b>a todos</b>", "languages": ["es", "fr"],
        "normalPrivateSkills": [{"name": "Masaje"}], "country": "ES", "city": "Sevilla",
        "height": 165, "weight": 55, "followers": 70, "lastBroadcast": "2026-12-18",
    }, "modelo")
    assert full["real_name"] == "Nombre Amateur" and full["birth_date"] == "1995-06-15"
    assert full["about"] == "Hola a todos"
    assert full["languages"] == ["español", "francés"]
    assert full["interests"] == ["Masaje"]
    extra = {x["key"]: x["value"] for x in full["extra"]}
    assert extra["height"] == "165 cm" and extra["weight"] == "55 kg"
    assert full["is_live"] is True and full["followers"] == 70


def test_media_file_validation_and_storage(tmp_path, monkeypatch):
    import asyncio
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")
    d = pr._media_dir("chaturbate", "Modelo")
    d.mkdir(parents=True)
    mid = "a1b2c3d4e5f60718"
    (d / f"{mid}.img").write_bytes(b"\x89PNG\r\n\x1a\nrest")
    f = pr.media_file("Chaturbate", "Modelo", mid)
    assert f == d / f"{mid}.img"
    assert pr.image_mime(f) == "image/png"
    # plataforma, usuario o id no válidos / traversal
    assert pr.media_file("../chaturbate", "Modelo", mid) is None
    assert pr.media_file("unknown", "Modelo", mid) is None
    assert pr.media_file("chaturbate", "../Modelo", mid) is None
    assert pr.media_file("chaturbate", "Modelo", "../../secret") is None
    assert pr.media_file("amateurtv", "Modelo", mid) is None

    calls = []

    async def fake_download(conn, url, dest, referer=""):
        calls.append(("img", url, referer))
        if "murl" in url:
            return False  # obliga a usar la miniatura de respaldo
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"\xff\xd8\xff\xe0fake")
        return True

    monkeypatch.setattr(pr, "_download_media", fake_download)

    async def fake_video(conn, url, dest, referer=""):
        assert url == "https://cdn.example/v.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"\x00\x00\x00\x18ftypmp42fake")
        return True

    monkeypatch.setattr(pr, "_download_video", fake_video)
    items = [
        {"kind": "photo", "title": "Pública", "source": "https://site.example/p", "image": "https://cdn.example/murl.jpg",
         "thumb": "https://cdn.example/turl.jpg", "referer": "https://site.example/"},
        {"kind": "video", "title": "Vídeo", "source": "https://site.example/v", "thumb": "https://cdn.example/v.jpg",
         "video_url": "https://cdn.example/v.mp4", "referer": "https://site.example/"},
    ]
    stored = asyncio.run(pr._store_media(object(), "chaturbate", "Modelo", items, origin="platform", limit_per_kind=(6, 4)))
    assert [s["kind"] for s in stored] == ["photo", "video"]
    assert all(s["origin"] == "platform" for s in stored)
    assert calls[0][:2] == ("img", "https://cdn.example/murl.jpg")
    assert any(c[1] == "https://cdn.example/turl.jpg" for c in calls)
    for s in stored:
        assert pr.media_file("chaturbate", "Modelo", s["id"]) is not None
    assert stored[1].get("video") is True
    video_file = pr.media_file("chaturbate", "Modelo", stored[1]["id"], video=True)
    assert video_file is not None
    assert pr.media_mime(video_file) == "video/mp4"


def test_expand_media_sources_uses_the_public_links():
    import asyncio
    from core.profiles import _expand_media_sources

    class Conn:
        async def photo_video_links(self, set_id):
            return {7: ["https://cdn.example/a.jpg", "https://cdn.example/b.jpg"],
                    8: ["https://cdn.example/v.mp4"]}[set_id]

    items = [
        {"kind": "photo", "title": "Conjunto", "url": "https://cdn.example/cover.jpg", "set_id": 7},
        {"kind": "video", "title": "Vídeo gratis", "url": "https://cdn.example/vcover.jpg", "set_id": 8},
        {"kind": "photo", "title": "Sin id", "url": "https://cdn.example/c.jpg"},
    ]
    out, failed = asyncio.run(_expand_media_sources(Conn(), items))
    assert failed == 0
    assert [x["url"] for x in out] == [
        "https://cdn.example/a.jpg", "https://cdn.example/b.jpg",
        "https://cdn.example/vcover.jpg", "https://cdn.example/c.jpg",
    ]
    assert out[0]["title"].endswith("(1/2)") and out[1]["title"].endswith("(2/2)")
    assert out[2]["video_url"] == "https://cdn.example/v.mp4"
    assert out[2]["kind"] == "video"


def test_media_wanted_detects_missing_and_truncated(tmp_path, monkeypatch):
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")
    assert pr.media_wanted("chaturbate", "Modelo", None)
    old = {"ok": True, "schema": pr.PROFILE_SCHEMA - 1, "fetched_at": 1, "media": []}
    assert pr.media_wanted("chaturbate", "Modelo", old)
    cur = {"ok": True, "schema": pr.PROFILE_SCHEMA, "fetched_at": 1, "media": []}
    assert not pr.media_wanted("chaturbate", "Modelo", cur)
    mid = "a1b2c3d4e5f60718"
    d = pr._media_dir("chaturbate", "Modelo")
    d.mkdir(parents=True)
    (d / f"{mid}.img").write_bytes(b"\xff\xd8\xff\xe0short")
    cur["media"] = [{"id": mid, "kind": "photo"}]
    assert pr.media_wanted("chaturbate", "Modelo", cur)
    (d / f"{mid}.img").write_bytes(b"\xff\xd8\xff\xe0" + b"x" * 10 + b"\xff\xd9")
    assert not pr.media_wanted("chaturbate", "Modelo", cur)
    cur["media"][0]["video"] = True
    assert pr.media_wanted("chaturbate", "Modelo", cur)
    (d / f"{mid}.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    assert not pr.media_wanted("chaturbate", "Modelo", cur)


def test_suggest_tags_from_public_profile():
    from core.profiles import suggest_tags
    prof = {
        "languages": ["español", "inglés"],
        "location": "Provincia de La Rioja, España",
        "interests": ["cute", "tattoos"],
        "extra": [{"key": "gender", "value": "Mujer"}, {"key": "rating", "value": "5"}],
    }
    assert suggest_tags(prof) == ["español", "inglés", "España", "cute", "tattoos", "Mujer"]
    assert suggest_tags(None) == []


def test_old_profile_schema_is_refreshed_once(tmp_path, monkeypatch):
    import asyncio
    import json
    import time
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")
    pr.CACHE_DIR.mkdir(parents=True)
    jp, _ = pr._paths("chaturbate", "Modelo")
    jp.write_text(json.dumps({
        "ok": True, "schema": pr.PROFILE_SCHEMA - 1, "fetched_at": time.time(),
        "media": [], "avatar_url": None,
    }), encoding="utf-8")
    calls = []

    async def fake_fetch(conn, user):
        calls.append(user)
        return {"ok": True, "avatar_url": None, "extra": [], "links": []}

    monkeypatch.setitem(pr.FETCHERS, "chaturbate", fake_fetch)
    res = asyncio.run(pr.get_profile({"chaturbate": object()}, "chaturbate", "Modelo"))
    assert res["cached"] is False and calls == ["Modelo"]
    assert res["schema"] == pr.PROFILE_SCHEMA
    res2 = asyncio.run(pr.get_profile({"chaturbate": object()}, "chaturbate", "Modelo"))
    assert res2["cached"] is True and len(calls) == 1


def test_without_online_hides_web_data():
    from core.profiles import _without_online

    p = {
        "ok": True, "online": {"status": "ok", "sources": [{"url": "https://x/"}]},
        "other_profiles": [{"platform": "stripchat"}],
        "media": [{"id": "a", "origin": "online"}, {"id": "b", "origin": "platform"}],
    }
    off = _without_online(p)
    assert "online" not in off and "other_profiles" not in off
    assert [m["id"] for m in off["media"]] == ["b"]


def test_auth_routes_for_profile_files_exist():
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent.joinpath("api.py").read_text(encoding="utf-8")
    assert 'add_get("/api/profile/media", get_profile_media)' in src
    # la ruta de avatar/media valida plataforma, usuario e id antes de servir archivos
    assert "profiles.profile_media_file(plat, user" in src
    assert "profiles.PLATFORM_LABELS" in src


def test_download_video_no_bloquea_el_bucle_al_escribir(tmp_path, monkeypatch):
    import asyncio
    import builtins
    import time
    from core import profiles

    class Content:
        async def iter_chunked(self, size):
            for part in (b"ftyp" + b"a" * (256 * 1024 - 4), b"b" * 256 * 1024, b"c" * 200):
                yield part

    class Resp:
        status = 200
        headers = {"Content-Type": "video/mp4"}
        content = Content()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class Session:
        def get(self, *args, **kwargs):
            return Resp()

    class Conn:
        session = Session()
        headers = {}

    real_open = builtins.open

    class SlowFile:
        def __init__(self, fh):
            self._fh = fh

        def write(self, data):
            time.sleep(0.08)
            return self._fh.write(data)

        def close(self):
            return self._fh.close()

    def slow_open(*args, **kwargs):
        return SlowFile(real_open(*args, **kwargs))

    monkeypatch.setattr(profiles, "open", slow_open, raising=False)
    dest = tmp_path / "video.mp4"

    async def run():
        ticks = 0

        async def heartbeat():
            nonlocal ticks
            while True:
                await asyncio.sleep(0.01)
                ticks += 1

        hb = asyncio.create_task(heartbeat())
        try:
            ok = await profiles._download_video(Conn(), "https://cdn.example/v.mp4", dest)
        finally:
            hb.cancel()
            try:
                await hb
            except asyncio.CancelledError:
                pass
        return ok, ticks

    ok, ticks = asyncio.run(run())
    assert ok is True
    assert dest.stat().st_size > 500 * 1024
    assert ticks >= 5  # el corazón del bucle siguió latiendo durante las escrituras lentas
    assert not list(tmp_path.glob("*.part"))


def test_download_avatar_corta_si_es_demasiado_grande(tmp_path):
    import asyncio
    from core import profiles

    class Content:
        async def iter_chunked(self, size):
            for _ in range(4):
                yield b"x" * (1024 * 1024)

    class Resp:
        status = 200
        headers = {"Content-Type": "image/jpeg"}
        content = Content()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class Session:
        def get(self, *args, **kwargs):
            return Resp()

    class Conn:
        session = Session()
        headers = {}

    dest = tmp_path / "avatar.jpg"
    asyncio.run(profiles._download_avatar(Conn(), "https://cdn.example/a.jpg", dest))
    assert not dest.exists()
    assert not (tmp_path / "avatar.imgpart").exists()


def test_download_video_limpia_part_al_cancelar(tmp_path):
    import asyncio
    from core import profiles

    started = asyncio.Event()
    release = asyncio.Event()

    class Content:
        async def iter_chunked(self, size):
            yield b"a" * 1024
            started.set()
            await release.wait()

    class Resp:
        status = 200
        headers = {"Content-Type": "video/mp4"}
        content = Content()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class Session:
        def get(self, *args, **kwargs):
            return Resp()

    class Conn:
        session = Session()
        headers = {}

    async def run():
        dest = tmp_path / "v.mp4"
        task = asyncio.create_task(profiles._download_video(Conn(), "https://cdn.example/v.mp4", dest))
        await asyncio.wait_for(started.wait(), timeout=2)
        await asyncio.sleep(0.02)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        else:
            raise AssertionError("se esperaba cancela")
        return dest

    dest = asyncio.run(run())
    assert not dest.exists()
    assert not (tmp_path / "v.part").exists()


def test_expand_media_sources_no_marca_pendiente_por_tope_o_lista_vacia(monkeypatch):
    import asyncio
    from core import profiles as pr

    calls = []

    class Conn:
        async def photo_video_links(self, set_id):
            calls.append(set_id)
            if set_id == 1:
                return []  # lista vacía legítima, no fallo
            return [f"https://cdn.example/{set_id}.jpg"]

    items = [{"set_id": i, "kind": "photo", "url": f"https://cdn.example/c{i}.jpg"} for i in range(1, 12)]
    real_sleep = pr.asyncio.sleep
    monkeypatch.setattr(pr.asyncio, "sleep", lambda *_: real_sleep(0))
    out, failed = asyncio.run(pr._expand_media_sources(Conn(), items))
    assert len(calls) == pr.MAX_GALLERY_SETS
    assert failed == 0
    assert len(out) == 1 + (pr.MAX_GALLERY_SETS - 1) + (len(items) - pr.MAX_GALLERY_SETS)


def test_expand_media_sources_si_cuenta_fallos_reales(monkeypatch):
    import asyncio
    from core import profiles as pr

    class Conn:
        async def photo_video_links(self, set_id):
            if set_id == 2:
                raise RuntimeError("red")
            return [f"https://cdn.example/{set_id}.jpg"]

    items = [{"set_id": i, "kind": "photo", "url": f"https://cdn.example/c{i}.jpg"} for i in (1, 2)]
    real_sleep = pr.asyncio.sleep
    monkeypatch.setattr(pr.asyncio, "sleep", lambda *_: real_sleep(0))
    out, failed = asyncio.run(pr._expand_media_sources(Conn(), items))
    assert failed == 1
    assert len(out) == 2


def test_store_media_registra_ids_fallidos(tmp_path, monkeypatch):
    import asyncio
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")

    async def fail_image(conn, url, dest, referer=""):
        return False

    monkeypatch.setattr(pr, "_download_media", fail_image)
    failed: list[str] = []
    items = [{"kind": "photo", "title": "Foto", "source": "https://site.example", "image": "https://cdn.example/a.jpg"}]
    stored = asyncio.run(pr._store_media(object(), "chaturbate", "Modelo", items,
                                         origin="platform", limit_per_kind=(6, 4), out_failed=failed))
    assert stored == []
    assert len(failed) == 1
    mid = failed[0]
    prof = {"ok": True, "schema": pr.PROFILE_SCHEMA, "media_pending": False,
            "media_failed": [mid], "media": [{"id": mid, "kind": "photo"}]}
    assert pr.media_wanted("chaturbate", "Modelo", prof) is True


def test_get_profile_timeout_al_expandir_devuelve_error_sin_cuelgue(tmp_path, monkeypatch):
    import asyncio
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")
    monkeypatch.setattr(pr, "EXPAND_MEDIA_TIMEOUT", 0.05)

    async def fake_fetch(conn, user):
        return {"ok": True, "_media_sources": [{"set_id": 1, "kind": "photo", "url": "https://cdn.example/c.jpg"}]}

    async def slow_expand(conn, items):
        await asyncio.sleep(5)
        return items, 0

    monkeypatch.setitem(pr.FETCHERS, "chaturbate", fake_fetch)
    monkeypatch.setattr(pr, "_expand_media_sources", slow_expand)
    res = asyncio.run(pr.get_profile({"chaturbate": object()}, "chaturbate", "Modelo", refresh=True))
    assert res.get("ok") is False
    assert "tardó demasiado" in res.get("msg", "")


def test_profile_locks_se_liberan_al_terminar():
    import asyncio
    from core import profiles

    profiles._locks.clear()
    profiles._LOCK_USERS.clear()

    async def scenario():
        order = []

        async def task(name: str):
            async with profiles._profile_lock("chaturbate__modelo"):
                order.append(name)
                await asyncio.sleep(0.01)
                order.append(name + "-fin")

        await asyncio.gather(task("a"), task("b"))
        return order

    order = asyncio.run(scenario())
    assert order in (["a", "a-fin", "b", "b-fin"], ["b", "b-fin", "a", "a-fin"])
    assert profiles._locks == {}
    assert profiles._LOCK_USERS == {}


def test_avatar_check_cache_se_capa(tmp_path, monkeypatch):
    import hashlib
    from core import profiles

    monkeypatch.setattr(profiles, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(profiles, "AVATAR_CHECK_MAX", 2)
    monkeypatch.setattr(profiles, "_GENERIC_AVATAR_SHA256",
                        {hashlib.sha256(b"generic").hexdigest()})
    profiles._AVATAR_CHECK.clear()
    try:
        for i in range(5):
            p = tmp_path / f"chat__u{i}.img"
            p.write_bytes(b"generic" if i == 0 else f"real{i}".encode())
            profiles.avatar_is_generic("chat", f"u{i}")
        assert len(profiles._AVATAR_CHECK) <= 2
    finally:
        profiles._AVATAR_CHECK.clear()


def test_avatar_keys_ignora_entradas_rotas(tmp_path, monkeypatch):
    from core import profiles

    monkeypatch.setattr(profiles, "CACHE_DIR", tmp_path)
    (tmp_path / "strip__b.img").write_bytes(b"ok")
    (tmp_path / "chat__a.img").write_bytes(b"ok")
    (tmp_path / "chat__vacio.img").write_bytes(b"")
    (tmp_path / "chat__dir.img").mkdir()
    (tmp_path / "sin_separador.img").write_bytes(b"ok")
    (tmp_path / "chat__nota.txt").write_bytes(b"ok")
    assert profiles.avatar_keys() == ["chat::a", "strip::b"]


def test_avatar_keys_es_seguro_con_hilos(tmp_path, monkeypatch):
    import threading
    from core import profiles

    monkeypatch.setattr(profiles, "CACHE_DIR", tmp_path)
    errors = []

    def writer(slot: int):
        for i in range(80):
            p = tmp_path / f"chat__u{slot}_{i}.img"
            try:
                p.write_bytes(b"x")
                p.unlink(missing_ok=True)
            except OSError:
                pass

    def reader():
        try:
            for _ in range(150):
                profiles.avatar_keys()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(k,)) for k in range(3)]
    threads += [threading.Thread(target=reader) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_cached_reutiliza_el_json_y_se_invalida_al_cambiar(tmp_path, monkeypatch):
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path)
    jp, _ = pr._paths("chaturbate", "Modelo")
    jp.write_text('{"ok": true, "user": "Modelo"}', encoding="utf-8")
    reads = []
    real_read = Path.read_text

    def counting_read(self, *args, **kwargs):
        if self == jp:
            reads.append(1)
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting_read)
    assert pr.cached("chaturbate", "Modelo")["user"] == "Modelo"
    assert pr.cached("chaturbate", "Modelo")["user"] == "Modelo"
    assert len(reads) == 1
    jp.write_text('{"ok": true, "user": "Modelo2"}', encoding="utf-8")
    assert pr.cached("chaturbate", "Modelo")["user"] == "Modelo2"
    assert len(reads) == 2
