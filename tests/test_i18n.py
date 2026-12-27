"""Textos en castellano e inglés (core/i18n.py)."""
import asyncio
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
    assert i18n.normalize_lang("fr") is None
    assert i18n.normalize_lang(None) is None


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


def test_frontend_locales_have_the_same_keys():
    root = Path(__file__).resolve().parent.parent / "app" / "src" / "lib" / "locales"

    def keys(name: str) -> set[str]:
        return set(re.findall(r'^\s*"([^"]+)":', (root / name).read_text(encoding="utf-8"), re.M))

    es, en = keys("es.ts"), keys("en.ts")
    assert es == en
    # Las cadenas nuevas de la interfaz que usan el motor también están en la app
    assert "state.stopped" in es
    assert "engine.portBusy" in en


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


def test_english_catalog_has_no_duplicate_keys():
    import ast
    src = Path(i18n.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "EN":
            keys = [k.value for k in node.value.keys if isinstance(k, ast.Constant)]
            assert len(keys) == len(set(keys))
            return
    raise AssertionError("EN catalog not found")
