from core import auto_tags


def test_auto_tags_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(auto_tags, "FILE", tmp_path / "auto_tags.json")
    assert auto_tags.load() == {}
    saved = auto_tags.set_tags("Chaturbate::Modelo",
                               ["España", "español", "español", "x" * 80])
    assert saved == ["España", "español", "x" * 30]
    assert auto_tags.get("chaturbate::modelo") == ["España", "español", "x" * 30]
    assert auto_tags.set_tags("chaturbate::modelo", []) == []
    assert auto_tags.load() == {}


def test_auto_tags_cache_invalida_si_cambia_el_archivo(tmp_path, monkeypatch):
    path = tmp_path / "auto_tags.json"
    monkeypatch.setattr(auto_tags, "FILE", path)
    path.write_text('{"chat::a": ["uno"]}', encoding="utf-8")
    assert auto_tags.load() == {"chat::a": ["uno"]}
    path.write_text('{"chat::a": ["uno", "dos"]}', encoding="utf-8")
    assert auto_tags.load() == {"chat::a": ["uno", "dos"]}
