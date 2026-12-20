from pathlib import Path

from core.profiles import _extras, _image_mime_bytes, _key, _links, _plain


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
    assert p["_media_sources"][0]["url"] == "https://img.example/preview.jpg"
    # edad oculta
    state["viewCam"]["model"]["isAgeHidden"] = True
    assert _parse_stripchat(state, "modelo")["age"] is None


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


def test_parse_bing_images_and_clean_online_results():
    import html as html_mod
    import json
    from core.profiles import _clean_online_results, _parse_bing_images

    def iusc(t, murl, turl, purl, desc=""):
        return ('<a class="iusc" m="%s" href="#">x</a>' % html_mod.escape(
            json.dumps({"t": t, "desc": desc, "murl": murl, "turl": turl, "purl": purl})))

    page = "".join([
        iusc("modelo chaturbate", "https://cdn.example/1.jpg", "https://th.example/1.jpg", "https://cdn.example/page1"),
        iusc("modelo chaturbate leak", "https://cdn.example/2.jpg", "https://th.example/2.jpg", "https://camwhores.tv/x"),
        iusc("modelo chaturbate onlyfans", "https://cdn.example/3.jpg", "https://th.example/3.jpg", "https://cdn.example/of"),
        iusc("otra modelo", "https://cdn.example/4.jpg", "https://th.example/4.jpg", "https://cdn.example/page4"),
        iusc("modelo receta", "https://cdn.example/5.jpg", "https://th.example/5.jpg", "https://cooking.example/5"),
        iusc("modelo chaturbate video", "https://cdn.example/6.jpg", "https://th.example/6.jpg", "https://pornhub.com/view_video.php?viewkey=abc"),
    ])
    parsed = _parse_bing_images(page)
    assert len(parsed) == 6
    assert parsed[0]["murl"] == "https://cdn.example/1.jpg"
    res = _clean_online_results(parsed, "modelo", "Modelo", "chaturbate")
    assert [x["source"] for x in res["photos"]] == ["https://cdn.example/page1"]
    assert res["photos"][0]["image"] == "https://cdn.example/1.jpg"
    assert [x["source"] for x in res["videos"]] == ["https://pornhub.com/view_video.php?viewkey=abc"]
    assert len(res["sources"]) == 2


def test_parse_bing_videos():
    import html as html_mod
    import json
    from core.profiles import _parse_bing_videos

    meta = html_mod.escape(json.dumps({
        "murl": "https://www.youtube.com/watch?v=abc", "turl": "https://th.bing.com/t.jpg",
        "pgurl": "https://www.youtube.com/watch?v=abc",
    }))
    page = f'<div mmeta="{meta}"><div class="mc_vtvc_title" title="Modelo chaturbate video"></div></div>'
    out = _parse_bing_videos(page)
    assert out == [{"t": "Modelo chaturbate video", "purl": "https://www.youtube.com/watch?v=abc",
                    "turl": "https://th.bing.com/t.jpg", "murl": "", "desc": ""}]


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
    items = [
        {"kind": "photo", "title": "Online", "source": "https://site.example/p", "image": "https://cdn.example/murl.jpg",
         "thumb": "https://bing.example/turl.jpg", "referer": "https://bing.example/"},
        {"kind": "video", "title": "Vídeo", "source": "https://site.example/v", "thumb": "https://bing.example/v.jpg",
         "referer": "https://bing.example/"},
    ]
    stored = asyncio.run(pr._store_media(object(), "chaturbate", "Modelo", items, origin="online", limit_per_kind=(6, 4)))
    assert [s["kind"] for s in stored] == ["photo", "video"]
    assert all(s["origin"] == "online" for s in stored)
    assert calls[0][:2] == ("img", "https://cdn.example/murl.jpg")
    assert any(c[1] == "https://bing.example/turl.jpg" for c in calls)
    for s in stored:
        assert pr.media_file("chaturbate", "Modelo", s["id"]) is not None


def test_get_profile_keeps_previous_online_on_search_error(tmp_path, monkeypatch):
    import asyncio
    import json
    from core import profiles as pr

    monkeypatch.setattr(pr, "CACHE_DIR", tmp_path / "profiles")
    monkeypatch.setattr(pr, "MEDIA_DIR", tmp_path / "profiles" / "media")
    pr.CACHE_DIR.mkdir(parents=True)
    mid = "0123456789abcdef"
    md = pr._media_dir("chaturbate", "Modelo")
    md.mkdir(parents=True)
    (md / f"{mid}.img").write_bytes(b"\xff\xd8\xff\xe0x")
    import time as _time
    old = {
        "ok": True, "fetched_at": _time.time(), "avatar_url": None,
        "online": {"status": "ok", "queried_at": 1, "sources": [{"title": "t", "url": "https://x.example/", "host": "x.example"}]},
        "other_profiles": [{"platform": "stripchat", "label": "Stripchat", "url": "https://stripchat.com/Modelo"}],
        "media": [{"id": mid, "kind": "photo", "title": "Foto", "source": "https://x.example/", "origin": "online", "host": "x.example"}],
        "extra": [],
    }
    jp, _ = pr._paths("chaturbate", "Modelo")
    jp.write_text(json.dumps(old), encoding="utf-8")

    async def fake_fetch(conn, user):
        return {"ok": True, "avatar_url": None, "extra": [], "links": [], "_media_sources": []}

    async def fake_online(*args, **kwargs):
        raise RuntimeError("HTTP 429")

    monkeypatch.setitem(pr.FETCHERS, "chaturbate", fake_fetch)
    monkeypatch.setattr(pr, "_online_enrich", fake_online)
    res = asyncio.run(pr.get_profile({"chaturbate": object()}, "chaturbate", "Modelo", refresh=True, online=True))
    assert res["online"]["status"] == "ok" and res["online"]["stale"] is True
    assert res["online"]["sources"][0]["host"] == "x.example"
    assert res["other_profiles"][0]["platform"] == "stripchat"
    assert any(m["id"] == mid and m["origin"] == "online" for m in res["media"])


def test_profile_online_search_setting(data_dir):
    from core.config_manager import ConfigManager, DEFAULT_CONFIG
    from web_panel import apply_settings_mapping

    assert DEFAULT_CONFIG["settings"]["profile_online_search"] is True
    cm = ConfigManager(data_dir / "config.yaml")
    # como en el formulario: la casilla ausente es desactivada
    apply_settings_mapping(cm, {}, manage_autostart=False)
    assert cm.data["settings"]["profile_online_search"] is False
    apply_settings_mapping(cm, {"profile_online_search": True}, manage_autostart=False)
    assert cm.data["settings"]["profile_online_search"] is True


def test_without_online_hides_web_data():
    from core.profiles import _without_online

    p = {
        "ok": True, "online": {"status": "ok", "sources": [{"url": "https://x/"}]},
        "other_profiles": [{"platform": "stripchat"}],
        "media": [{"id": "a", "origin": "online"}, {"id": "b", "origin": "platform"}],
    }
    off = _without_online(p, online=False)
    assert "online" not in off and "other_profiles" not in off
    assert [m["id"] for m in off["media"]] == ["b"]
    assert _without_online(p, online=True) is p


def test_auth_routes_for_profile_files_exist():
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent.joinpath("api.py").read_text(encoding="utf-8")
    assert 'add_get("/api/profile/media", get_profile_media)' in src
    # la ruta de avatar/media valida plataforma, usuario e id antes de servir archivos
    assert "profiles.media_file(plat, user" in src
    assert "profiles.PLATFORM_LABELS" in src
