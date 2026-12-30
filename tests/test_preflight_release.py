import json
from pathlib import Path

from scripts import preflight_release


def _tree(tmp_path: Path, version: str = "1.2.3") -> Path:
    (tmp_path / "app/src-tauri").mkdir(parents=True)
    (tmp_path / "app/src-tauri/tauri.conf.json").write_text(json.dumps({
        "version": version,
        "plugins": {"updater": {"requireSignedVersion": True}},
    }), encoding="utf-8")
    (tmp_path / "app/package.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    (tmp_path / "app/package-lock.json").write_text(
        json.dumps({"version": version, "packages": {"": {"version": version}}}), encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(f"# Changelog\n\n## {version} - 2026-01-01\n\n### Fixed\n- Something\n", encoding="utf-8")
    notes = tmp_path / "packaging/release-notes"
    notes.mkdir(parents=True)
    (notes / f"{version}.md").write_text(
        "<!-- lang:en -->\n### Fixed\n- Something\n\n<!-- lang:es -->\n### Corregido\n- Algo\n", encoding="utf-8"
    )
    return tmp_path


def test_preflight_accepts_a_valid_release(tmp_path):
    assert preflight_release.check_release(_tree(tmp_path), "1.2.3") == []


def test_preflight_reports_version_and_notes_errors(tmp_path):
    root = _tree(tmp_path, "1.2.3")
    (root / "app/package.json").write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
    (root / "packaging/release-notes/1.2.3.md").unlink()
    errors = preflight_release.check_release(root, "1.2.3")
    assert any("app/package.json" in e for e in errors)
    assert any("release-notes/1.2.3.md" in e for e in errors)


def test_preflight_requires_both_language_sections(tmp_path):
    root = _tree(tmp_path)
    (root / "packaging/release-notes/1.2.3.md").write_text("<!-- lang:en -->\nOnly English\n", encoding="utf-8")
    errors = preflight_release.check_release(root, "1.2.3")
    assert any("lang:es" in e for e in errors)


def test_preflight_detecta_nota_sin_la_vineta_del_changelog(tmp_path):
    root = _tree(tmp_path)
    (root / "packaging/release-notes/1.2.3.md").write_text(
        "<!-- lang:en -->\n### Fixed\n- Unrelated entry\n\n"
        "<!-- lang:es -->\n### Corregido\n- Entrada sin relación\n",
        encoding="utf-8",
    )
    errors = preflight_release.check_release(root, "1.2.3")
    assert any("CHANGELOG" in e and "viñeta" in e for e in errors)


def test_repo_release_notes_cover_their_changelog_sections():
    root = Path(__file__).resolve().parents[1]
    notes_dir = root / "packaging" / "release-notes"
    for notes_path in sorted(notes_dir.glob("*.md")):
        tag = notes_path.stem
        errors = preflight_release.check_release(root, tag)
        assert not any("viñeta" in e for e in errors), (tag, errors)


def test_preflight_exige_firma_con_version_en_el_updater(tmp_path):
    root = _tree(tmp_path)
    cfg_path = root / "app/src-tauri/tauri.conf.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg["plugins"]["updater"].pop("requireSignedVersion")
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    errors = preflight_release.check_release(root, "1.2.3")
    assert any("requireSignedVersion" in e for e in errors)
