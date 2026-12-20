import yaml

from core.models_store import PRIORITY_VALUES, ModelsStore


def _store(tmp_path, text: str) -> ModelsStore:
    path = tmp_path / "models.yaml"
    path.write_text(text, encoding="utf-8")
    return ModelsStore(path)


def test_priority_accepts_spanish_and_english(tmp_path):
    store = _store(tmp_path, """models:
  - platform: chaturbate
    username: alta
    priority: alta
  - platform: chaturbate
    username: high
    priority: high
  - platform: chaturbate
    username: normal
    priority: normal
  - platform: chaturbate
    username: low
    priority: low
  - platform: chaturbate
    username: legacy
    priority: 2
""")
    assert {m.username: m.priority for m in store.all()} == {
        "alta": 2, "high": 2, "normal": 1, "low": 0, "legacy": 2,
    }
    assert PRIORITY_VALUES["baja"] == 0
    assert PRIORITY_VALUES["high"] == 2


def test_duplicate_models_are_ignored(tmp_path):
    store = _store(tmp_path, """models:
  - platform: Chaturbate
    username: User
  - platform: chaturbate
    username: user
""")
    assert len(store.all()) == 1


def test_export_import_roundtrip_never_overwrites(tmp_path):
    source = _store(tmp_path, """models:
  - platform: chaturbate
    username: uno
    enabled: false
    notify: true
    priority: alta
    tags: [favorito]
    notes: hola
""")
    exported = yaml.safe_load(source.export_yaml())
    assert exported["models"][0]["username"] == "uno"

    other = tmp_path / "other.yaml"
    other.write_text("models: []\n", encoding="utf-8")
    target = ModelsStore(other)

    assert target.import_models(exported) == (1, 0)
    assert target.import_models(exported) == (0, 1)  # reimportar no duplica ni pisa
    model = target.all()[0]
    assert model.enabled is False
    assert model.notify is True
    assert model.priority == 2
    assert model.tags == ["favorito"]


def test_import_accepts_a_plain_list(tmp_path):
    target = _store(tmp_path, "models: []\n")
    entries = [
        {"platform": "stripchat", "username": "dos"},
        {"platform": "stripchat", "username": "dos"},
    ]
    assert target.import_models(entries) == (1, 0)  # el duplicado de entrada se ignora
    assert target.import_models(entries) == (0, 1)  # y al repetir ya existe

def test_per_model_settings_are_filtered_and_saved(tmp_path):
    store = _store(tmp_path, "models:\n  - platform: chaturbate\n    username: Modelo\n")
    m = store.set_settings("chaturbate::modelo", {
        "recording_quality": "720p", "folder_per_model": "0", "no_permitido": "x",
        "watermark_text": "  ",
    })
    assert m is not None
    assert m.settings == {"recording_quality": "720p", "folder_per_model": False}
    assert store.get_settings("chaturbate::modelo") == m.settings
    again = ModelsStore(store.path)
    assert again.get_settings("chaturbate::modelo") == m.settings
    assert again.set_settings("chaturbate::modelo", {}).settings == {}
