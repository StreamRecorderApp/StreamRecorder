from core import favorites, playlists, tags, watched


def test_tags(data_dir):
    assert tags.load() == {}
    assert tags.set_tags("Modelo/Chaturbate/a.mp4", ["HD", "hd", "favorito"]) == ["HD", "favorito"]
    assert tags.load() == {"modelo/chaturbate/a.mp4": ["HD", "favorito"]}
    assert tags.all_tags() == ["favorito", "HD"]

    tags.set_tags("Modelo/Stripchat/b.mp4", ["HD"])
    assert tags.all_tags() == ["favorito", "HD"]

    tags.set_tags("Modelo/Chaturbate/a.mp4", [])
    assert tags.load() == {"modelo/stripchat/b.mp4": ["HD"]}


def test_playlists(data_dir):
    assert playlists.apply("create", "Lista", ["b.mp4", "a.mp4"])[0]
    assert not playlists.apply("create", "Lista")[0]  # ya existe

    assert playlists.apply("add", "Lista", ["c.mp4", "a.mp4"])[0]
    assert playlists.load()[0]["items"] == ["b.mp4", "a.mp4", "c.mp4"]

    assert playlists.apply("move", "Lista", index=0, delta=2)[0]
    assert playlists.load()[0]["items"] == ["a.mp4", "c.mp4", "b.mp4"]

    assert playlists.apply("remove", "Lista", ["c.mp4"])[0]
    assert playlists.load()[0]["items"] == ["a.mp4", "b.mp4"]

    assert playlists.apply("rename", "Lista", new_name="Otra")[0]
    assert playlists.load()[0]["name"] == "Otra"

    assert playlists.apply("delete", "Otra")[0]
    assert playlists.load() == []


def test_favorites_and_watched(data_dir):
    assert favorites.load() == set()
    assert favorites.set_fav("Modelo/a.mp4", True) is True
    assert favorites.load() == {"modelo/a.mp4"}
    assert favorites.is_fav("Modelo/A.mp4")
    favorites.set_fav("Modelo/a.mp4", False)
    assert favorites.load() == set()

    assert watched.mark(["Modelo/a.mp4", "Modelo/b.mp4"]) == 2
    assert watched.load() == {"modelo/a.mp4", "modelo/b.mp4"}
    assert watched.mark(["Modelo/a.mp4"], on=False) == -1
    assert watched.load() == {"modelo/b.mp4"}


def test_prune_caches_quita_entradas_y_archivos_huerfanos(tmp_path, monkeypatch):
    import hashlib
    import json

    from core import library

    out = tmp_path / "recordings"
    out.mkdir()
    video_path = out / "Modelo-Chaturbate-2026-01-01T00_00_00.mp4"
    video_path.write_bytes(b"x" * 16)
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    video = library.Video(video_path, "chaturbate::modelo", 1.0, 16, "Modelo", "Chaturbate")
    valid_key = library._cache_key(video)
    stale_key = valid_key.rsplit("|", 2)[0] + "|1|1"
    monkeypatch.setattr(library, "_DUR_CACHE", {valid_key: 12.0, stale_key: 1.0})
    monkeypatch.setattr(library, "_JUNK_CACHE", {valid_key: [], stale_key: ["x"]})
    monkeypatch.setattr(library, "_DUR_DIRTY", False)
    thumbs = tmp / ".libthumbs"
    frames = tmp / ".libframes"
    thumbs.mkdir()
    frames.mkdir()
    good = hashlib.sha1(valid_key.encode()).hexdigest()[:16]
    bad = hashlib.sha1(stale_key.encode()).hexdigest()[:16]
    (thumbs / f"{good}.jpg").write_bytes(b"ok")
    (thumbs / f"{good}_strip.jpg").write_bytes(b"ok")
    (thumbs / f"{bad}.jpg").write_bytes(b"ok")
    (frames / f"{good}_5.jpg").write_bytes(b"ok")
    (frames / f"{bad}_5.jpg").write_bytes(b"ok")
    (tmp / ".library_durations.json").write_text(json.dumps({valid_key: 12.0, stale_key: 1.0}), encoding="utf-8")
    (tmp / ".library_junk.json").write_text(json.dumps({valid_key: [], stale_key: ["x"]}), encoding="utf-8")

    assert library.prune_caches([video], tmp, force=True) is True
    assert library._DUR_CACHE == {valid_key: 12.0}
    assert library._JUNK_CACHE == {valid_key: []}
    assert (thumbs / f"{good}.jpg").exists() and (thumbs / f"{good}_strip.jpg").exists()
    assert not (thumbs / f"{bad}.jpg").exists()
    assert (frames / f"{good}_5.jpg").exists()
    assert not (frames / f"{bad}_5.jpg").exists()
    assert set(json.loads((tmp / ".library_durations.json").read_text(encoding="utf-8"))) == {valid_key}
    assert set(json.loads((tmp / ".library_junk.json").read_text(encoding="utf-8"))) == {valid_key}


def test_prune_caches_no_se_salta_con_monotonic_pequeno(tmp_path, monkeypatch):
    from core import library

    out = tmp_path / "out"
    out.mkdir()
    video_path = out / "Modelo-Chaturbate-2026-01-01T00_00_00.mp4"
    video_path.write_bytes(b"x")
    video = library.Video(video_path, "chaturbate::modelo", 1.0, 1, "Modelo", "Chaturbate")
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setattr(library.time, "monotonic", lambda: 5.0)
    monkeypatch.setattr(library, "_LAST_PRUNE", {})
    assert library.prune_caches([video], tmp) is True
    assert library.prune_caches([video], tmp) is False
