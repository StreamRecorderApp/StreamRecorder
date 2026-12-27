"""Selector de idioma de las notas de release en GitHub (details con name)."""
import importlib.util
from pathlib import Path
import json

SCRIPT = Path(__file__).resolve().parent.parent / "packaging" / "release_body.py"
SPEC = importlib.util.spec_from_file_location("release_body", SCRIPT)
release_body = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_body)


def test_release_body_makes_an_exclusive_language_accordion():
    notes = (
        "<!-- lang:es -->\n### Corregido\n- Algo\n\n"
        "<!-- lang:en -->\n### Fixed\n- Something\n"
    )
    out = release_body.release_body(notes)
    assert out.count('name="lang"') == 2
    assert '<details open name="lang">\n<summary>English</summary>' in out
    assert "<details name=\"lang\">\n<summary>Español</summary>" in out
    # El inglés va primero y abierto; el castellano cerrado
    assert out.index("<summary>English</summary>") < out.index("<summary>Español</summary>")
    assert "### Fixed" in out and "### Corregido" in out
    assert "<!-- lang:" not in out


def test_release_body_without_marks_is_kept_as_is():
    text = "### Fixed\n- Something\n"
    assert release_body.release_body(text) == text.strip()


def test_release_body_reads_latest_json_notes():
    notes = "<!-- lang:en -->\nEnglish\n\n<!-- lang:es -->\nCastellano\n"
    parsed = json.loads(json.dumps({"notes": notes}))
    out = release_body.release_body(parsed["notes"])
    assert "English" in out and "Castellano" in out
    assert out.startswith('<details open name="lang">')
