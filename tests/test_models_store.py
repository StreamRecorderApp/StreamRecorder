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


def test_migra_models_yaml_una_vez_y_conserva_copia(tmp_path):
    legacy = tmp_path / "models.yaml"
    legacy.write_text("""models:
  - platform: chaturbate
    username: Uno
    enabled: false
    priority: alta
    tags: [favorito]
  - platform: stripchat
    username: Dos
""", encoding="utf-8")
    store = ModelsStore(legacy)
    assert store.path == tmp_path / "models.db"
    assert sorted(m.username for m in store.all()) == ["Dos", "Uno"]
    assert store.get("chaturbate::uno").enabled is False
    assert store.get("chaturbate::uno").priority == 2
    assert (tmp_path / "models.yaml.migrated").exists()
    assert not legacy.exists()

    # La base ya existe: el YAML antiguo no se vuelve a importar.
    (tmp_path / "models.yaml").write_text(
        "models:\n  - platform: chaturbate\n    username: Nuevo\n", encoding="utf-8")
    again = ModelsStore(tmp_path / "models.db")
    assert sorted(m.username for m in again.all()) == ["Dos", "Uno"]


def test_cambios_por_modelo_se_persisten_y_otra_conexion_los_detecta(tmp_path):
    db = tmp_path / "models.db"
    one = ModelsStore(db)
    one.add("Chaturbate", "Uno")
    one.add("Chaturbate", "Dos")
    two = ModelsStore(db)
    assert two.count() == 2

    one.toggle_enabled("chaturbate::uno")
    assert one.is_enabled("chaturbate::uno") is False
    assert two.is_enabled("chaturbate::uno") is True  # aún no recargó
    two.reload_if_changed()
    assert two.is_enabled("chaturbate::uno") is False

    two.set_priority("chaturbate::dos", 2)
    one.reload_if_changed()
    assert one.get_priority("chaturbate::dos") == 2

    assert two.remove("chaturbate", "dos") is True
    one.reload_if_changed()
    assert one.count() == 1 and one.find("Chaturbate", "Dos") is None


def test_miles_de_modelos_con_busquedas_indexadas_y_cambios_rapidos(tmp_path):
    import time

    store = ModelsStore(tmp_path / "models.db")
    entries = [
        {"platform": "Chaturbate", "username": f"user_{i}", "priority": i % 3}
        for i in range(3000)
    ]
    assert store.import_models(entries) == (3000, 0)
    assert len(store._by_key) == 3000

    t0 = time.perf_counter()
    for model in store.all():
        store.get_priority(model.key)
        store.get_settings(model.key)
        store.wants_notify(model.key)
        store.is_enabled(model.key)
    assert time.perf_counter() - t0 < 0.5  # antes ~4 s con búsqueda lineal

    t0 = time.perf_counter()
    store.toggle_enabled("chaturbate::user_0")
    assert time.perf_counter() - t0 < 0.2  # solo toca una fila
    again = ModelsStore(store.path)
    assert again.count() == 3000
    assert again.is_enabled("chaturbate::user_0") is False


def test_migracion_legacy_vacia_no_reimporta_urls(tmp_path):
    (tmp_path / "models.yaml").write_text("models: []\n", encoding="utf-8")
    store = ModelsStore(tmp_path / "models.yaml")
    urls = tmp_path / "urls.txt"
    urls.write_text("https://chaturbate.com/foo/\n", encoding="utf-8")
    assert store.migrate(lambda u: ("Chaturbate", "foo"), urls, tmp_path / "none.json") is False
    assert store.count() == 0
    assert urls.exists()


def test_migracion_de_urls_en_base_nueva(tmp_path):
    store = ModelsStore(tmp_path / "models.db")
    urls = tmp_path / "urls.txt"
    urls.write_text("https://chaturbate.com/foo/\n", encoding="utf-8")
    assert store.migrate(lambda u: ("Chaturbate", "foo"), urls, tmp_path / "none.json") is True
    assert store.get("chaturbate::foo") is not None
    assert not urls.exists() and (tmp_path / "urls.txt.bak").exists()


def test_migracion_legacy_se_reintenta_si_el_yaml_estaba_a_medias(tmp_path):
    legacy = tmp_path / "models.yaml"
    legacy.write_text("models: [roto\n", encoding="utf-8")
    store = ModelsStore(legacy)
    assert store.count() == 0
    assert legacy.exists()
    legacy.write_text("models:\n  - platform: chaturbate\n    username: Uno\n", encoding="utf-8")
    again = ModelsStore(legacy)
    assert again.count() == 1
    assert (tmp_path / "models.yaml.migrated").exists()


def test_revision_cambia_con_las_modificaciones(tmp_path):
    store = ModelsStore(tmp_path / "models.db")
    start = store.revision
    store.add("Chaturbate", "Uno")
    after_add = store.revision
    assert after_add > start
    store.toggle_enabled("chaturbate::uno")
    assert store.revision > after_add
    other = ModelsStore(store.path)
    other.set_priority("chaturbate::uno", 2)
    before = store.revision
    store.reload_if_changed()
    assert store.revision > before
