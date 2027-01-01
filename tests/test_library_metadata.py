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


def test_prune_caches_normaliza_rutas_no_canonicas(tmp_path, monkeypatch):
    import hashlib
    import os
    from pathlib import Path
    import subprocess

    from core import library

    out = tmp_path / "recordings"
    out.mkdir()
    video_path = out / "Modelo-Chaturbate-2026-01-01T00_00_00.mp4"
    video_path.write_bytes(b"x" * 16)
    tmp = tmp_path / "tmp"
    tmp.mkdir()

    # Thumbnails and frames are generated from resolve_library_video (resolved paths).
    resolved = library.resolve_library_video(out, video_path.name)
    assert resolved is not None
    valid_key = library._cache_key(resolved)
    stale_key = valid_key.rsplit("|", 2)[0] + "|1|1"
    good = hashlib.sha1(valid_key.encode()).hexdigest()[:16]
    bad = hashlib.sha1(stale_key.encode()).hexdigest()[:16]
    thumbs = tmp / ".libthumbs"
    frames = tmp / ".libframes"
    thumbs.mkdir()
    frames.mkdir()
    (thumbs / f"{good}.jpg").write_bytes(b"ok")
    (thumbs / f"{good}_strip.jpg").write_bytes(b"ok")
    (thumbs / f"{bad}.jpg").write_bytes(b"stale")
    (frames / f"{good}_5.jpg").write_bytes(b"ok")
    (frames / f"{bad}_5.jpg").write_bytes(b"stale")

    link = tmp_path / "recordings-link"
    try:
        link.symlink_to(out, target_is_directory=True)
    except OSError:
        assert os.name == "nt"
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(out)],
            check=True, capture_output=True,
        )

    variant_dirs = [out / ".." / "recordings", link]
    if os.name == "nt":
        variant_dirs.append(Path(str(out).swapcase()))
    monkeypatch.chdir(tmp_path)
    variant_dirs.insert(0, Path("recordings"))

    for variant in variant_dirs:
        monkeypatch.setattr(library, "_DUR_CACHE", {valid_key: 12.0, stale_key: 1.0})
        monkeypatch.setattr(library, "_JUNK_CACHE", {valid_key: [], stale_key: ["x"]})
        monkeypatch.setattr(library, "_DUR_DIRTY", False)
        monkeypatch.setattr(library, "_LAST_PRUNE", {})
        videos = library.list_videos(variant)
        assert len(videos) == 1, variant
        assert library.prune_caches(videos, tmp, force=True, output_dir=variant) is True
        assert library._DUR_CACHE == {valid_key: 12.0}
        assert library._JUNK_CACHE == {valid_key: []}
        assert (thumbs / f"{good}.jpg").exists() and (thumbs / f"{good}_strip.jpg").exists()
        assert not (thumbs / f"{bad}.jpg").exists()
        assert (frames / f"{good}_5.jpg").exists()
        assert not (frames / f"{bad}_5.jpg").exists()


def test_prune_caches_aborta_si_biblioteca_no_disponible(tmp_path, monkeypatch):
    import hashlib

    from core import library

    tmp = tmp_path / "tmp"
    tmp.mkdir()
    missing = tmp_path / "unidad-desconectada" / "recordings"
    key = "cualquier|16|1"
    digest = hashlib.sha1(key.encode()).hexdigest()[:16]
    thumbs = tmp / ".libthumbs"
    frames = tmp / ".libframes"
    thumbs.mkdir()
    frames.mkdir()
    (thumbs / f"{digest}.jpg").write_bytes(b"ok")
    (frames / f"{digest}_1.jpg").write_bytes(b"ok")
    monkeypatch.setattr(library, "_DUR_CACHE", {key: 10.0})
    monkeypatch.setattr(library, "_JUNK_CACHE", {key: []})
    monkeypatch.setattr(library, "_LAST_PRUNE", {})

    videos = library.list_videos(missing)
    assert videos == []
    assert library.library_available(missing) is False
    assert library.prune_caches(videos, tmp, force=True, output_dir=missing) is False
    assert library._DUR_CACHE == {key: 10.0}
    assert library._JUNK_CACHE == {key: []}
    assert (thumbs / f"{digest}.jpg").exists()
    assert (frames / f"{digest}_1.jpg").exists()

    file_out = tmp_path / "no-es-carpeta"
    file_out.write_text("x", encoding="utf-8")
    assert library.library_available(file_out) is False
    assert library.prune_caches(videos, tmp, force=True, output_dir=file_out) is False
    assert library._DUR_CACHE == {key: 10.0}
    assert (thumbs / f"{digest}.jpg").exists()


def test_save_duration_cache_conserva_dirty_si_falla_escritura(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from core import library

    cache_file = tmp_path / "tmp" / ".library_durations.json"
    monkeypatch.setattr(library, "_DUR_CACHE", {"clave|16|1": 12.5})
    monkeypatch.setattr(library, "_DUR_DIRTY", True)

    real_write_text = Path.write_text
    state = {"failed": False}

    def flaky_write_text(self, *args, **kwargs):
        if not state["failed"]:
            state["failed"] = True
            raise OSError("disco lleno")
        return real_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", flaky_write_text)

    library.save_duration_cache(cache_file)
    assert library.duration_cache_dirty() is True
    assert not cache_file.exists()

    library.save_duration_cache(cache_file)
    assert library.duration_cache_dirty() is False
    assert json.loads(cache_file.read_text(encoding="utf-8")) == {"clave|16|1": 12.5}


def test_save_duration_cache_no_pisa_cambios_concurrentes(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from core import library

    cache_file = tmp_path / "tmp" / ".library_durations.json"
    monkeypatch.setattr(library, "_DUR_CACHE", {"a|1|1": 1.0})
    monkeypatch.setattr(library, "_DUR_DIRTY", True)

    real_write_text = Path.write_text
    state = {"first": True}

    def concurrent_write_text(self, *args, **kwargs):
        if state["first"]:
            state["first"] = False
            # Simula otro hilo que añade una duración mientras se serializa la instantánea.
            with library._DUR_LOCK:
                library._DUR_CACHE["b|2|2"] = 2.0
                library._DUR_DIRTY = True
                library._DUR_GEN += 1
        return real_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", concurrent_write_text)

    library.save_duration_cache(cache_file)
    assert library.duration_cache_dirty() is True

    monkeypatch.setattr(Path, "write_text", real_write_text)
    library.save_duration_cache(cache_file)
    assert library.duration_cache_dirty() is False
    assert json.loads(cache_file.read_text(encoding="utf-8")) == {"a|1|1": 1.0, "b|2|2": 2.0}


def test_cache_keys_migran_claves_legadas_sin_huerfanos(tmp_path, monkeypatch):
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
    current_key = library._cache_key(video)
    legacy_path = out / ".." / "recordings" / video_path.name
    legacy_key = f"{legacy_path}|{video.size}|{video_path.stat().st_mtime:.0f}"
    assert legacy_key != current_key
    stale_key = current_key.rsplit("|", 2)[0] + "|1|1"

    monkeypatch.setattr(library, "_DUR_CACHE", {})
    monkeypatch.setattr(library, "_JUNK_CACHE", {})
    monkeypatch.setattr(library, "_DUR_DIRTY", False)
    monkeypatch.setattr(library, "_LAST_PRUNE", {})

    thumbs = tmp / ".libthumbs"
    frames = tmp / ".libframes"
    thumbs.mkdir()
    frames.mkdir()
    old_digest = hashlib.sha1(legacy_key.encode()).hexdigest()[:16]
    new_digest = hashlib.sha1(current_key.encode()).hexdigest()[:16]
    stale_digest = hashlib.sha1(stale_key.encode()).hexdigest()[:16]
    (thumbs / f"{old_digest}.jpg").write_bytes(b"thumb")
    (thumbs / f"{old_digest}_strip.jpg").write_bytes(b"strip")
    (frames / f"{old_digest}_5.jpg").write_bytes(b"frame")
    (thumbs / f"{stale_digest}.jpg").write_bytes(b"stale")
    (frames / f"{stale_digest}_5.jpg").write_bytes(b"stale")
    (tmp / ".library_durations.json").write_text(
        json.dumps({legacy_key: 42.0, stale_key: 1.0}), encoding="utf-8"
    )
    (tmp / ".library_junk.json").write_text(
        json.dumps({legacy_key: [], stale_key: ["x"]}), encoding="utf-8"
    )

    assert library.prune_caches([video], tmp, force=True, output_dir=out) is True

    assert library._DUR_CACHE == {current_key: 42.0}
    assert library._JUNK_CACHE == {current_key: []}
    assert (thumbs / f"{new_digest}.jpg").read_bytes() == b"thumb"
    assert (thumbs / f"{new_digest}_strip.jpg").read_bytes() == b"strip"
    assert (frames / f"{new_digest}_5.jpg").read_bytes() == b"frame"
    for folder, names in (
        (thumbs, [f"{old_digest}.jpg", f"{old_digest}_strip.jpg", f"{stale_digest}.jpg"]),
        (frames, [f"{old_digest}_5.jpg", f"{stale_digest}_5.jpg"]),
    ):
        assert not any((folder / name).exists() for name in names)
    assert set(json.loads((tmp / ".library_durations.json").read_text(encoding="utf-8"))) == {current_key}
    assert set(json.loads((tmp / ".library_junk.json").read_text(encoding="utf-8"))) == {current_key}


def test_video_duration_migra_cache_legado_al_cargar(tmp_path, monkeypatch):
    import json

    from core import library

    out = tmp_path / "recordings"
    out.mkdir()
    video_path = out / "Modelo-Chaturbate-2026-01-01T00_00_00.mp4"
    video_path.write_bytes(b"x" * 16)
    video = library.Video(video_path, "chaturbate::modelo", 1.0, 16, "Modelo", "Chaturbate")
    current_key = library._cache_key(video)
    legacy_path = out / ".." / "recordings" / video_path.name
    legacy_key = f"{legacy_path}|{video.size}|{video_path.stat().st_mtime:.0f}"
    cache_file = tmp_path / "tmp" / ".library_durations.json"
    cache_file.parent.mkdir()
    cache_file.write_text(json.dumps({legacy_key: 33.0}), encoding="utf-8")
    monkeypatch.setattr(library, "_DUR_CACHE", {})
    monkeypatch.setattr(library, "_DUR_DIRTY", False)

    def fail_run(*args, **kwargs):
        raise AssertionError("no debe ejecutar ffprobe si la duración está en la caché migrada")

    monkeypatch.setattr(library.subprocess, "run", fail_run)

    assert library.video_duration(video, "ffmpeg", cache_file) == 33.0
    assert library._DUR_CACHE == {current_key: 33.0}
    assert library.duration_cache_dirty() is True


def test_prune_caches_poda_biblioteca_vacia_accesible(tmp_path, monkeypatch):
    import hashlib

    from core import library

    out = tmp_path / "recordings"
    out.mkdir()
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    key = "viejo|16|1"
    digest = hashlib.sha1(key.encode()).hexdigest()[:16]
    thumbs = tmp / ".libthumbs"
    frames = tmp / ".libframes"
    thumbs.mkdir()
    frames.mkdir()
    (thumbs / f"{digest}.jpg").write_bytes(b"old")
    (frames / f"{digest}_1.jpg").write_bytes(b"old")
    monkeypatch.setattr(library, "_DUR_CACHE", {key: 10.0})
    monkeypatch.setattr(library, "_JUNK_CACHE", {key: []})
    monkeypatch.setattr(library, "_DUR_DIRTY", False)
    monkeypatch.setattr(library, "_LAST_PRUNE", {})

    videos = library.list_videos(out)
    assert videos == []
    assert library.library_available(out) is True
    assert library.prune_caches(videos, tmp, force=True, output_dir=out) is True
    assert library._DUR_CACHE == {}
    assert library._JUNK_CACHE == {}
    assert not (thumbs / f"{digest}.jpg").exists()
    assert not (frames / f"{digest}_1.jpg").exists()
