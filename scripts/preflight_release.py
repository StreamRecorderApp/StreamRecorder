#!/usr/bin/env python3
"""Comprueba que una etiqueta de release es coherente antes de publicarla.

Valida la versión en los ficheros de la app, la sección del CHANGELOG y las notas bilingües.
Uso: python scripts/preflight_release.py 0.15.0-beta.10
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
TAG_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z][0-9A-Za-z.-]*)?$")


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_release(root: Path, tag: str) -> list[str]:
    errors: list[str] = []
    if not TAG_RE.match(tag):
        errors.append(f"tag con formato no válido: {tag!r}")
    tauri = _read_json(root / "app/src-tauri/tauri.conf.json")
    tauri_version = tauri.get("version") if isinstance(tauri, dict) else None
    if tauri_version != tag:
        errors.append(f"app/src-tauri/tauri.conf.json: versión {tauri_version!r}, se espera {tag!r}")
    updater = tauri.get("plugins", {}).get("updater") if isinstance(tauri, dict) else None
    if not isinstance(updater, dict) or updater.get("requireSignedVersion") is not True:
        errors.append("app/src-tauri/tauri.conf.json: falta plugins.updater.requireSignedVersion=true")
    package = _read_json(root / "app/package.json")
    package_version = package.get("version") if isinstance(package, dict) else None
    if package_version != tag:
        errors.append(f"app/package.json: versión {package_version!r}, se espera {tag!r}")
    lock = _read_json(root / "app/package-lock.json")
    if isinstance(lock, dict):
        if lock.get("version") != tag:
            errors.append(f"app/package-lock.json: versión {lock.get('version')!r}, se espera {tag!r}")
        packages = lock.get("packages")
        root_pkg = packages.get("") if isinstance(packages, dict) else None
        if not isinstance(root_pkg, dict) or root_pkg.get("version") != tag:
            errors.append("app/package-lock.json: packages[''].version no coincide con el tag")
    else:
        errors.append("app/package-lock.json no se pudo leer")
    changelog = root / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8") if changelog.is_file() else ""
    if not re.search(rf"^## {re.escape(tag)}(?:\s|$)", text, re.M):
        errors.append(f"CHANGELOG.md: falta la sección '## {tag}'")
    notes_path = root / "packaging/release-notes" / f"{tag}.md"
    if not notes_path.is_file():
        errors.append(f"falta {notes_path.relative_to(root)}")
    else:
        notes = notes_path.read_text(encoding="utf-8")
        for marker in ("<!-- lang:en -->", "<!-- lang:es -->"):
            if marker not in notes:
                errors.append(f"{notes_path.relative_to(root)}: falta {marker}")
        if "<!-- lang:en -->" in notes and "<!-- lang:es -->" in notes:
            en, _, es = notes.partition("<!-- lang:es -->")
            if not en.replace("<!-- lang:en -->", "").strip():
                errors.append(f"{notes_path.relative_to(root)}: sección en inglés vacía")
            if not es.strip():
                errors.append(f"{notes_path.relative_to(root)}: sección en español vacía")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate release tag, versions and notes.")
    parser.add_argument("tag", help="Release tag, for example 0.15.0-beta.10")
    parser.add_argument("--root", default=str(ROOT), help="Repository root")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    errors = check_release(root, args.tag)
    if errors:
        for error in errors:
            print(f"[x] {error}", file=sys.stderr)
        return 1
    print(f"Release {args.tag}: version, changelog and bilingual notes OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
