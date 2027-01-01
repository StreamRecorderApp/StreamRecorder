import json
from pathlib import Path

import yaml

from scripts import preflight_release

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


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


def test_preflight_rechaza_vineta_inventada_que_solo_comparte_palabras_genericas(tmp_path):
    root = _tree(tmp_path)
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 1.2.3 - 2026-01-01\n\n### Fixed\n- Fix release notes test\n",
        encoding="utf-8",
    )
    (root / "packaging/release-notes/1.2.3.md").write_text(
        "<!-- lang:en -->\n### Fixed\n"
        "- Release preflight validates app versions, changelog section, "
        "bilingual notes and signed updater requirement before build.\n\n"
        "<!-- lang:es -->\n### Corregido\n- Algo\n",
        encoding="utf-8",
    )
    errors = preflight_release.check_release(root, "1.2.3")
    assert any("CHANGELOG" in e and "viñeta" in e for e in errors)


def test_preflight_exige_cubrir_tokens_distintivos_de_la_vineta(tmp_path):
    root = _tree(tmp_path)
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 1.2.3 - 2026-01-01\n\n### Fixed\n"
        "- Update release notes test camera_pipeline\n",
        encoding="utf-8",
    )
    (root / "packaging/release-notes/1.2.3.md").write_text(
        "<!-- lang:en -->\n### Fixed\n- Update release notes and test\n\n"
        "<!-- lang:es -->\n### Corregido\n- Algo\n",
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
    for tag in ("0.15.0-beta.10", "0.15.0-beta.11"):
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


def test_build_workflow_y_preflight_usan_el_mismo_formato_de_tag(tmp_path):
    build_text = (WORKFLOWS / "build.yml").read_text(encoding="utf-8")
    build = yaml.safe_load(build_text)
    triggers = build.get("on", build.get(True))
    assert triggers["push"]["tags"] == ["[0-9]*"]
    assert "v*" not in build_text

    root = _tree(tmp_path)
    assert preflight_release.check_release(root, "1.2.3") == []
    errors = preflight_release.check_release(root, "v1.2.3")
    assert any("formato no válido" in e for e in errors)
    assert preflight_release.TAG_RE.match("0.15.0-beta.11")


def test_docs_de_firma_coinciden_con_workflows_y_secretos_reales():
    readme = (ROOT / "packaging" / "signing" / "README.md").read_text(encoding="utf-8")
    for obsolete in (
        "APPLE_CERTIFICATE",
        "APPLE_CERTIFICATE_PASSWORD",
        "signCommand",
        "next tagged build signs the app",
    ):
        assert obsolete not in readme, f"README menciona configuración obsoleta: {obsolete}"

    sign_windows = (WORKFLOWS / "sign-windows.yml").read_text(encoding="utf-8")
    for name in (
        "SIGNPATH_API_TOKEN",
        "SIGNPATH_ORGANIZATION_ID",
        "SIGNPATH_PROJECT_SLUG",
        "SIGNPATH_SIGNING_POLICY_SLUG",
    ):
        assert name in sign_windows
        assert name in readme

    assert "Firmar Windows" in readme
    assert "Firmar macOS" in readme
    assert "without a `v` prefix" in readme
    assert ".github/workflows/sign-windows.yml" in readme
    for marker in (
        "tauri signer sign --app-version",
        "verify_tauri_signature.py",
        "latest.json",
    ):
        assert marker in sign_windows
        assert marker in readme

    for workflow in WORKFLOWS.glob("*.yml"):
        assert "secrets.APPLE_" not in workflow.read_text(encoding="utf-8"), workflow.name
