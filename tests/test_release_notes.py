"""Notas de release: cuerpo de GitHub y latest.json a partir de un fichero bilingüe o del CHANGELOG."""
import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release_notes.py"
SPEC = importlib.util.spec_from_file_location("release_notes", SCRIPT)
release_notes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_notes)


def test_release_notes_prefers_the_bilingual_file(tmp_path):
    notes_dir = tmp_path / "release-notes"
    notes_dir.mkdir()
    (notes_dir / "1.2.3.md").write_text(
        "<!-- lang:en -->\n### Fixed\n- Algo\n\n<!-- lang:es -->\n### Corregido\n- Algo\n",
        encoding="utf-8",
    )
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("## 1.2.3 - 2026-01-01\n\n### Fixed\n- Del changelog\n", encoding="utf-8")

    out = release_notes.release_notes("1.2.3", notes_dir=notes_dir, changelog=changelog)

    assert "<!-- lang:es -->" in out and "### Corregido" in out
    assert "Del changelog" not in out


def test_release_notes_falls_back_to_the_changelog_section(tmp_path):
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        "# Changelog\n\n## Unreleased\n\n## 2.0.0 - 2026-02-02\n\n### Fixed\n- Nuevo\n\n"
        "## 1.9.0 - 2026-01-01\n\n### Fixed\n- Viejo\n",
        encoding="utf-8",
    )

    out = release_notes.release_notes("2.0.0", notes_dir=tmp_path / "nope", changelog=changelog)

    assert out.strip() == "### Fixed\n- Nuevo"
    assert "Viejo" not in out


def test_release_notes_empty_when_version_is_missing(tmp_path):
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("## 1.0.0 - 2026-01-01\n\n### Fixed\n- Algo\n", encoding="utf-8")

    assert release_notes.release_notes("9.9.9", notes_dir=tmp_path / "nope", changelog=changelog) == ""


def test_beta8_notes_file_is_bilingual():
    root = Path(__file__).resolve().parent.parent
    notes = (root / "packaging" / "release-notes" / "0.15.0-beta.8.md").read_text(encoding="utf-8")
    assert "<!-- lang:en -->" in notes and "<!-- lang:es -->" in notes
    assert "### Fixed" in notes and "### Corregido" in notes


def test_get_release_falls_back_to_the_release_list_for_drafts(monkeypatch):
    calls = []

    def fake_request(url, token, method="GET", data=None, extra=None):
        calls.append(url)
        if "/releases/tags/" in url:
            raise RuntimeError("GitHub API HTTP 404 for GET tags")
        return b'[{"id": 7, "tag_name": "1.2.3-beta.1", "draft": true}]'

    monkeypatch.setattr(release_notes, "_request", fake_request)
    release = release_notes._get_release("owner/repo", "1.2.3-beta.1", "token")
    assert release["id"] == 7
    assert any("/releases?per_page=100&page=1" in url for url in calls)


def test_set_body_keeps_the_tag_name_for_drafts(monkeypatch):
    sent = {}

    def fake_request(url, token, method="GET", data=None, extra=None):
        sent["data"] = json.loads(data.decode("utf-8"))
        return b"{}"

    monkeypatch.setattr(release_notes, "_request", fake_request)
    release_notes._set_body(
        "owner/repo",
        {"id": 7, "tag_name": "1.2.3-beta.1", "draft": True},
        "notes",
        "token",
    )
    assert sent["data"] == {"body": "notes", "tag_name": "1.2.3-beta.1"}
