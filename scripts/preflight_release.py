#!/usr/bin/env python3
"""Comprueba que una etiqueta de release es coherente antes de publicarla.

Valida la versión en los ficheros de la app, la sección del CHANGELOG y las notas bilingües.
La etiqueta es la versión sin prefijo `v` (p. ej. `0.15.0` o `0.15.0-beta.10`).
Uso: python scripts/preflight_release.py 0.15.0-beta.10
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
# Sin prefijo `v`: la etiqueta debe coincidir con la versión de los ficheros de la app.
TAG_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z][0-9A-Za-z.-]*)?$")
_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_STOPWORDS = frozenset(
    """
    a an and are as at be been being but by can could did do does each for from had has have
    how in into is it its may more most no not of on one only or other our out over per same
    should so some than that the their them then there these they this those through to two
    under up use used using via was we were what when where which while who will with would
    you your
    """.split()
)
# Calibrado con las notas reales: 0.15.0-beta.10/beta.11 cubren sus viñetas con
# >= 0.76 de tokens; 0.15.0-beta.9 baja a 0.64 en una paráfrasis sin tokens
# distintivos y a 0.44 en otra que conserva el número distintivo (429). 0.25
# dejaba pasar una viñeta inventada que solo compartía palabras genéricas
# ("release", "notes", "fix", "test").
_MIN_BULLET_COVERAGE = 0.6
_MIN_DISTINCTIVE_BULLET_COVERAGE = 0.4
# Tokens distintivos: números e identificadores/rutas con guion bajo.
_MIN_DISTINCTIVE_COVERAGE = 0.5


def _changelog_section(text: str, tag: str) -> str:
    heading = re.search(rf"^## {re.escape(tag)}(?:\s|$).*$", text, re.M)
    if not heading:
        return ""
    rest = text[heading.end():]
    next_heading = re.search(r"^## ", rest, re.M)
    return rest[: next_heading.start()] if next_heading else rest


def _markdown_bullets(text: str) -> list[str]:
    bullets: list[str] = []
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("- "):
            if current is not None:
                bullets.append(current)
            current = line[2:].strip()
        elif line.startswith("#") or not line.strip():
            if current is not None:
                bullets.append(current)
                current = None
        elif current is not None:
            current += " " + line.strip()
    if current is not None:
        bullets.append(current)
    return bullets


def _bullet_tokens(text: str) -> set[str]:
    return {
        token
        for token in _TOKEN_RE.findall(text.lower())
        if len(token) >= 3 and token not in _STOPWORDS
    }


def _distinctive_tokens(tokens: set[str]) -> set[str]:
    return {token for token in tokens if "_" in token or any(ch.isdigit() for ch in token)}


def _bullet_covered(bullet: str, notes_bullets: list[str]) -> bool:
    expected = _bullet_tokens(bullet)
    if not expected:
        return True
    distinctive = _distinctive_tokens(expected)
    min_coverage = _MIN_DISTINCTIVE_BULLET_COVERAGE if distinctive else _MIN_BULLET_COVERAGE
    for note in notes_bullets:
        note_tokens = _bullet_tokens(note)
        shared = expected & note_tokens
        if len(shared) / len(expected) < min_coverage:
            continue
        if distinctive:
            distinctive_shared = distinctive & note_tokens
            if len(distinctive_shared) / len(distinctive) < _MIN_DISTINCTIVE_COVERAGE:
                continue
        return True
    return False


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_release(root: Path, tag: str) -> list[str]:
    errors: list[str] = []
    if not TAG_RE.match(tag):
        errors.append(
            f"tag con formato no válido: {tag!r} "
            "(se espera X.Y.Z o X.Y.Z-prerelease, sin prefijo v)"
        )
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
    notes_rel = notes_path.relative_to(root).as_posix()
    if not notes_path.is_file():
        errors.append(f"falta {notes_rel}")
    else:
        notes = notes_path.read_text(encoding="utf-8")
        for marker in ("<!-- lang:en -->", "<!-- lang:es -->"):
            if marker not in notes:
                errors.append(f"{notes_rel}: falta {marker}")
        if "<!-- lang:en -->" in notes and "<!-- lang:es -->" in notes:
            en, _, es = notes.partition("<!-- lang:es -->")
            en_body = en.replace("<!-- lang:en -->", "").strip()
            if not en_body:
                errors.append(f"{notes_rel}: sección en inglés vacía")
            if not es.strip():
                errors.append(f"{notes_rel}: sección en español vacía")
            notes_bullets = _markdown_bullets(en_body)
            for bullet in _markdown_bullets(_changelog_section(text, tag)):
                if not _bullet_covered(bullet, notes_bullets):
                    snippet = bullet if len(bullet) <= 80 else bullet[:77] + "..."
                    errors.append(
                        f"{notes_rel}: la sección en inglés no incluye la viñeta del "
                        f"CHANGELOG: {snippet!r}"
                    )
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
