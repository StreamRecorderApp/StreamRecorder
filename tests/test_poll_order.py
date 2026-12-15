from main import interleave_platforms


def test_interleave_platforms_alterna():
    models = [
        {"platform": "Chaturbate", "username": "a"},
        {"platform": "Chaturbate", "username": "b"},
        {"platform": "Chaturbate", "username": "c"},
        {"platform": "AmateurTV", "username": "x"},
        {"platform": "Stripchat", "username": "s"},
    ]
    out = interleave_platforms(models)
    assert [m["username"] for m in out] == ["a", "x", "s", "b", "c"]
    # no se pierde ni se repite ninguno
    assert sorted(m["username"] for m in out) == ["a", "b", "c", "s", "x"]


def test_interleave_platforms_con_una_sola():
    models = [{"platform": "AmateurTV", "username": "x"}, {"platform": "AmateurTV", "username": "y"}]
    assert [m["username"] for m in interleave_platforms(models)] == ["x", "y"]


def test_interleave_platforms_vacio():
    assert interleave_platforms([]) == []
