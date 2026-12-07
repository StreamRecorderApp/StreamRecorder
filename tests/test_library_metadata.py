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
