"""Textos de la app en varios idiomas (core/i18n.py + catálogos)."""
import ast
import asyncio
import json
import re
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from core import i18n


@pytest.fixture(autouse=True)
def _restore_language():
    before = i18n.get_language()
    yield
    i18n.set_language(before)


def test_normalize_language_codes():
    assert i18n.normalize_lang("ES") == "es"
    assert i18n.normalize_lang("es-ES") == "es"
    assert i18n.normalize_lang("en_US") == "en"
    assert i18n.normalize_lang("xx") is None
    assert i18n.normalize_lang(None) is None
    assert i18n.normalize_lang("es") in i18n.SUPPORTED


def test_default_is_spanish_and_unknown_text_is_kept():
    i18n.set_language("es")
    assert i18n.get_language() == "es"
    assert i18n.tr("Vigilancia y grabación iniciadas.") == "Vigilancia y grabación iniciadas."
    assert i18n.tr("Texto que no está en el catálogo") == "Texto que no está en el catálogo"


def test_english_exact_template_with_values():
    i18n.set_language("en")
    assert i18n.tr("Vigilancia y grabación iniciadas.") == "Watching and recording started."
    assert i18n.tr("Añadidos {added} modelo(s).", added=3) == "Added 3 model(s)."
    assert i18n.tr("En espera de turno") == "Waiting for a slot"


def test_tr_acepta_text_como_valor_de_plantilla():
    """El parámetro de tr() es posicional: una plantilla con {text} no debe chocar."""
    i18n.set_language("es")
    assert i18n.tr("Fallo: {text}", text="sin acceso") == "Fallo: sin acceso"
    i18n.set_language("en")
    assert i18n.tr("[!] {user}: conexión de AmateurTV interrumpida ({text}); se reintenta",
                   user="Modelo", text="sin acceso") == (
        "[!] Modelo: AmateurTV connection interrupted (sin acceso); retrying")
    assert i18n.tr("Vídeo {v} · Audio {a}", v=167, a=169) == "Video 167 · Audio 169"


def test_english_translates_stored_formatted_text():
    """Los motivos guardados ya formateados también se entienden en inglés."""
    i18n.set_language("en")
    text = i18n.tr("En directo, pero está en privado: no hay emisión pública que grabar")
    assert text == "Live, but in a private show: there's no public stream to record"
    assert i18n.tr("fuera del horario de grabación (23:00–08:00)") == (
        "outside the recording schedule (23:00–08:00)")


def test_disk_warning_is_translated_as_a_whole():
    i18n.set_language("en")
    text = i18n.tr("Grabación pausada por poco espacio (mínimo 20 GB): C: (grabaciones): 3.2 GB libres")
    assert text == "Recording paused because of low disk space (minimum 20 GB): C: (recordings): 3.2 GB free"


def test_request_language_overrides_global_and_resets():
    i18n.set_language("es")
    token = i18n.set_request_language("en")
    try:
        assert i18n.get_language() == "en"
        assert i18n.tr("Poco espacio en disco") == "Low disk space"
    finally:
        i18n.reset_request_language(token)
    assert i18n.get_language() == "es"
    assert i18n.tr("Poco espacio en disco") == "Poco espacio en disco"


def _frontend_catalog(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    pairs = re.findall(r'^\s*"((?:\\.|[^"\\])+)":\s*"((?:\\.|[^"\\])*)",?$', text, re.M)
    return dict(pairs)


def test_frontend_locales_have_the_same_keys_and_are_registered():
    root = Path(__file__).resolve().parent.parent / "app" / "src" / "lib" / "locales"
    files = sorted(p for p in root.glob("*.ts") if p.name != "index.ts")
    assert len(files) >= 2
    catalogs = {p.stem: _frontend_catalog(p) for p in files}
    en = catalogs["en"]
    index = (root / "index.ts").read_text(encoding="utf-8")
    placeholders = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
    for code, cat in catalogs.items():
        assert set(cat) == set(en), f"{code}.ts no tiene las mismas claves que en.ts"
        assert f'"./{code}"' in index, f"{code}.ts no está registrado en locales/index.ts"
        for key in en:
            assert cat[key].strip(), f"{code}.ts: traducción vacía para {key}"
            assert set(placeholders.findall(cat[key])) == set(placeholders.findall(en[key])), (
                f"{code}.ts: marcadores distintos en {key}")
    # Las cadenas que usa el motor también están en la app
    assert "state.stopped" in catalogs["es"]
    assert "engine.portBusy" in en
    assert "tray.open" in en and "tray.open" in catalogs["es"]


def test_api_language_middleware_reads_header_and_query():
    import api

    async def handler(_request):
        return web.Response(text=i18n.get_language())

    def run(request):
        return asyncio.run(api.lang_guard(request, handler)).text

    i18n.set_language("es")
    header = make_mocked_request("GET", "/api/state", headers={"X-SR-Lang": "en"})
    assert run(header) == "en"
    query = make_mocked_request("GET", "/api/state?lang=en")
    assert run(query) == "en"
    plain = make_mocked_request("GET", "/api/state")
    assert run(plain) == "es"
    # El idioma de la petición no cambia el general del motor
    assert i18n.get_language() == "es"


def test_legacy_html_is_translated_without_touching_markup():
    html = ('<p title="Borrar vídeo">Guardar ajustes</p>'
            '<script>const a = "No se pudo borrar.";</script>')
    i18n.set_language("en")
    out = i18n.tr_html(html)
    assert 'title="Delete video"' in out
    assert "Save settings" in out
    assert "Couldn't delete." in out
    assert out.count("<script>") == 1 and out.count("</script>") == 1
    i18n.set_language("es")
    assert i18n.tr_html(html) == html


def test_runtime_logs_and_platform_reasons_are_english():
    """#15: los print y motivos del motor también se traducen con el idioma en inglés."""
    i18n.set_language("en")
    assert i18n.tr("[+] Grabando: {name}", name="Modelo-Stripchat") == "[+] Recording: Modelo-Stripchat"
    assert i18n.tr("[!] Error comprobando {username} ({platform}): {reason}",
                   username="u", platform="Chaturbate",
                   reason="the platform took too long") == (
        "[!] Error checking u (Chaturbate): the platform took too long")
    assert i18n.tr("En directo, pero está en privado: no hay emisión pública que grabar") == (
        "Live, but in a private show: there's no public stream to record")
    assert i18n.tr("En directo, pero solo se puede ver {media}: no se puede grabar",
                   media="audio") == "Live, but only audio can be watched: it can't be recorded"
    assert i18n.tr("[-] Limpieza automática ({reason}): {name}", reason="old", name="a.mp4") == (
        "[-] Automatic cleanup (old): a.mp4")
    assert i18n.tr("fragmento fMP4 truncado (caja {name})", name="mdat").startswith("fMP4 fragment truncated")
    i18n.set_language("es")
    assert i18n.tr("[+] Grabando: {name}", name="Modelo-Stripchat") == "[+] Grabando: Modelo-Stripchat"


def test_english_warnings_use_warn_prefix():
    i18n.set_language("en")
    line = i18n.tr("[aviso] {session}: la lista de {track} devolvió {why}; se reintenta",
                   session="S", track="video", why="HTTP 403")
    assert line == "[warn] S: the video playlist returned HTTP 403; retrying"
    note = i18n.tr("[i] {title}: {message}", title="Video ready", message="x.mp4")
    assert note == "[i] Video ready: x.mp4"
    i18n.set_language("es")
    assert i18n.tr("[aviso] {session}: la lista de {track} devolvió {why}; se reintenta",
                   session="S", track="video", why="HTTP 403").startswith("[aviso]")


def test_system_language_fallback(monkeypatch):
    # En Windows se consulta primero la API de locale del sistema.
    monkeypatch.setattr(i18n, "_windows_locale_name", lambda: "")
    monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("Spanish_Spain", "cp1252"))
    assert i18n.system_language() == "es"
    monkeypatch.setattr(i18n.locale, "getlocale", lambda: ("French_France", "cp1252"))
    assert i18n.system_language() == "en"
    monkeypatch.setattr(i18n.locale, "getlocale", lambda: (None, None))
    monkeypatch.setenv("LANG", "es_ES.UTF-8")
    assert i18n.system_language() == "es"


def test_engine_language_is_saved_in_app_state(tmp_path):
    from core.app_state import AppState
    path = tmp_path / "app_state.json"
    state = AppState(path)
    state.set_language("en")
    state.set_recording_was_on(True)
    loaded = AppState(path)
    assert loaded.language == "en"
    assert loaded.recording_was_on is True


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        assert key not in out, f"clave duplicada: {key!r}"
        out[key] = value
    return out


def test_backend_catalogs_are_complete_and_consistent():
    folder = Path(i18n.__file__).resolve().parent / "locales"
    catalogs = {}
    for path in sorted(folder.glob("*.json")):
        catalogs[path.stem] = json.loads(path.read_text(encoding="utf-8"),
                                         object_pairs_hook=_no_duplicates)
    assert "en" in catalogs
    en = catalogs["en"]
    assert en == i18n.EN
    placeholders = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::[^}]*)?\}")
    for code, cat in catalogs.items():
        assert set(cat) == set(en), f"{code}.json no tiene las mismas claves que en.json"
        for key, value in cat.items():
            assert isinstance(value, str) and value.strip(), f"{code}.json: traducción vacía para {key}"
            assert set(placeholders.findall(key)) == set(placeholders.findall(value)), (
                f"{code}.json: marcadores distintos en {key}")
            if key.startswith("[aviso]"):
                assert value.startswith("[warn]"), (
                    f"{code}.json: los avisos deben empezar por [warn]: {key}")


def test_adding_a_language_is_just_a_json_file(tmp_path, monkeypatch):
    originals = Path(i18n.__file__).resolve().parent / "locales"
    (tmp_path / "en.json").write_text((originals / "en.json").read_text(encoding="utf-8"),
                                      encoding="utf-8")
    (tmp_path / "xx.json").write_text(json.dumps({
        "Poco espacio en disco": "LOW_DISK_XX",
    }), encoding="utf-8")
    monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
    try:
        i18n.reload_catalogs()
        assert i18n.normalize_lang("xx") == "xx"
        i18n.set_language("xx")
        assert i18n.tr("Poco espacio en disco") == "LOW_DISK_XX"
        # clave sin traducir en xx: se usa el inglés de reserva
        assert i18n.tr("Vigilancia detenida.") == "Watching stopped."
    finally:
        monkeypatch.undo()
        i18n.reload_catalogs()
        i18n.set_language("es")


def test_all_literal_engine_messages_have_a_translation():
    root = Path(__file__).resolve().parent.parent
    skip_dirs = {".venv-mac", "node_modules", ".git", "build", "dist", "__pycache__", "tests"}
    missing = []
    for path in root.rglob("*.py"):
        if any(part in skip_dirs for part in path.parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if name != "tr" or not node.args:
                continue
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                text = arg.value
                if text not in i18n.EN and not any(
                        rx.fullmatch(text) for rx, _, _ in i18n._patterns("en")):
                    missing.append((str(path.relative_to(root)), node.lineno, text))
    assert missing == []


def test_tr_js_translates_template_literals_and_strings():
    i18n.set_language("en")
    js = ('confirm(`¿Borrar definitivamente "${it.name}"?`); '
          "el.textContent = 'Sin vista previa';")
    out = i18n.tr_js(js)
    assert 'Delete "${it.name}" permanently?' in out
    assert "'No preview'" in out
    assert "¿Borrar" not in out and "Sin vista previa" not in out


def test_frontend_literal_translation_keys_exist():
    root = Path(__file__).resolve().parent.parent / "app" / "src"
    locales = root / "lib" / "locales"
    en = _frontend_catalog(locales / "en.ts")
    es = _frontend_catalog(locales / "es.ts")
    missing = []
    for path in root.rglob("*"):
        if path.suffix not in (".ts", ".svelte") or locales in path.parents:
            continue
        text = path.read_text(encoding="utf-8")
        for key in re.findall(r'(?<![A-Za-z0-9_])t\(\s*"([^"]+)"(?!\s*\+)', text):
            if key not in en or key not in es:
                missing.append((str(path.relative_to(root)), "t", key))
        for key in re.findall(r'(?<![A-Za-z0-9_])tp\(\s*"([^"]+)"', text):
            if key in en and key in es:
                continue
            for suffix in ("one", "other"):
                full = f"{key}.{suffix}"
                if full not in en or full not in es:
                    missing.append((str(path.relative_to(root)), "tp", full))
    assert missing == []


def test_issue19_startup_log_lines_are_english():
    i18n.set_language("en")
    lines = [
        i18n.tr("[i] Prioridad del motor bajada ({applied}) para no quitar fps a otros programas",
                applied=i18n.tr("por debajo de lo normal")),
        i18n.tr("=== StreamRecorder iniciado (Ctrl+C para detener) ==="),
        i18n.tr("[i] Lista de modelos: {path}", path="C:/datos/models.yaml"),
        i18n.tr("[i] Panel web: {url}", url="http://127.0.0.1:8085"),
    ]
    assert lines == [
        "[i] Engine priority lowered (below normal) so it doesn't steal FPS from other programs",
        "=== StreamRecorder started (Ctrl+C to stop) ===",
        "[i] Model list: C:/datos/models.yaml",
        "[i] Web panel: http://127.0.0.1:8085",
    ]


def test_engine_init_language_prefers_saved_then_system(tmp_path, monkeypatch):
    state = tmp_path / "app_state.json"
    state.write_text(json.dumps({"language": "en"}), encoding="utf-8")
    monkeypatch.setattr(i18n, "system_language", lambda: "es")
    assert i18n.init_language(state) == "en"
    empty = tmp_path / "empty_state.json"
    assert i18n.init_language(empty) == "es"
