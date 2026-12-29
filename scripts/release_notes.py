#!/usr/bin/env python3
"""Fija las notas de una release en el cuerpo de GitHub y en latest.json.

tauri-action genera `latest.json` con `notes` vacío si el workflow no le pasa
`releaseBody`, así que el diálogo de actualización de la app decía «Esta versión
no trae notas del parche». Este script rellena las dos cosas a partir de
`packaging/release-notes/<tag>.md` (notas bilingües con marcas `<!-- lang:xx -->`).
Si no existe ese fichero, usa la sección del CHANGELOG para esa versión (solo
inglés), de modo que nunca se queda sin notas.

Uso:
    python scripts/release_notes.py --tag 0.15.0-beta.8 --token "$GH_TOKEN"
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
NOTES_DIR = ROOT / "packaging" / "release-notes"
CHANGELOG = ROOT / "CHANGELOG.md"
DEFAULT_REPO = "StreamRecorderApp/StreamRecorder"


def _load_release_body():
    spec = importlib.util.spec_from_file_location("release_body", ROOT / "packaging" / "release_body.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def notes_from_changelog(text: str, version: str) -> str:
    """Sección `## <version> ...` del CHANGELOG, sin el encabezado."""
    lines = text.replace("\r\n", "\n").split("\n")
    start = None
    for index, line in enumerate(lines):
        match = re.match(r"^##\s+(\S+)", line)
        if not match:
            continue
        if match.group(1) == version:
            start = index + 1
            continue
        if start is not None:
            return "\n".join(lines[start:index]).strip() + "\n"
    if start is not None:
        return "\n".join(lines[start:]).strip() + "\n"
    return ""


def release_notes(version: str, notes_dir: Path = NOTES_DIR, changelog: Path = CHANGELOG) -> str:
    """Notas de la versión: el fichero bilingüe si existe; si no, el CHANGELOG."""
    file = notes_dir / f"{version}.md"
    if file.is_file():
        return file.read_text(encoding="utf-8").strip() + "\n"
    if changelog.is_file():
        return notes_from_changelog(changelog.read_text(encoding="utf-8"), version)
    return ""


def _headers(token: str) -> dict:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "StreamRecorderApp-release-notes",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _request(url: str, token: str, method: str = "GET", data: bytes | None = None,
             extra: dict | None = None) -> bytes:
    headers = _headers(token)
    if extra:
        headers.update(extra)
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"GitHub API HTTP {error.code} for {method} {url}: {detail}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach GitHub API: {error.reason}") from error


def _get_release(repo: str, tag: str, token: str) -> dict:
    """Busca la release por tag, incluyendo borradores.

    El endpoint `/releases/tags/<tag>` responde 404 para un borrador; en ese caso se
    recorre la lista de releases (que sí incluye borradores con permisos de escritura)
    hasta encontrar el tag.
    """
    try:
        body = _request(f"https://api.github.com/repos/{repo}/releases/tags/{urllib.parse.quote(tag)}", token)
        return json.loads(body.decode("utf-8"))
    except RuntimeError as error:
        if "HTTP 404" not in str(error):
            raise
    page = 1
    while True:
        body = _request(f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}", token)
        releases = json.loads(body.decode("utf-8"))
        if not isinstance(releases, list) or not releases:
            break
        for release in releases:
            if release.get("tag_name") == tag:
                return release
        if len(releases) < 100:
            break
        page += 1
    raise RuntimeError(f"Release {tag} not found in {repo} (including drafts)")


def _set_body(repo: str, release: dict, body: str, token: str) -> None:
    payload: dict = {"body": body}
    # Al parchear un borrador, GitHub puede cambiar tag_name a «untagged-...» si no se envía.
    if release.get("tag_name"):
        payload["tag_name"] = release["tag_name"]
    _request(
        f"https://api.github.com/repos/{repo}/releases/{release['id']}",
        token,
        method="PATCH",
        data=json.dumps(payload).encode("utf-8"),
        extra={"Content-Type": "application/json"},
    )


def _replace_asset(repo: str, release: dict, name: str, content: bytes, content_type: str, token: str) -> None:
    for asset in release.get("assets") or []:
        if asset.get("name") == name and asset.get("id") is not None:
            _request(f"https://api.github.com/repos/{repo}/releases/assets/{asset['id']}", token, method="DELETE")
    upload_url = (
        f"https://uploads.github.com/repos/{repo}/releases/{release['id']}/assets"
        f"?name={urllib.parse.quote(name)}"
    )
    _request(upload_url, token, method="POST", data=content, extra={"Content-Type": content_type})


def _set_manifest_notes(repo: str, release: dict, notes: str, token: str) -> bool:
    manifest_asset = next(
        (a for a in release.get("assets") or [] if a.get("name") == "latest.json" and a.get("id") is not None),
        None,
    )
    if manifest_asset is None:
        return False
    raw = _request(f"https://api.github.com/repos/{repo}/releases/assets/{manifest_asset['id']}", token,
                   extra={"Accept": "application/octet-stream"})
    manifest = json.loads(raw.decode("utf-8"))
    manifest["notes"] = notes
    content = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _replace_asset(repo, release, "latest.json", content, "application/json", token)
    return True


def update_release_notes(repo: str, tag: str, token: str) -> int:
    """Actualiza cuerpo y latest.json de la release. Devuelve 0 si no hay notas."""
    release = _get_release(repo, tag, token)
    notes = release_notes(tag)
    if not notes.strip():
        return 0
    body = _load_release_body().release_body(notes)
    _set_body(repo, release, body, token)
    if not _set_manifest_notes(repo, release, notes, token):
        print(f"[i] {tag}: sin latest.json todavía; solo se actualizó el cuerpo", file=sys.stderr)
    return len(notes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set the release notes body and latest.json notes.")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--token", default=None)
    args = parser.parse_args(argv)
    token = args.token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("A GitHub token is required (--token, GH_TOKEN or GITHUB_TOKEN)", file=sys.stderr)
        return 2
    try:
        size = update_release_notes(args.repo, args.tag, token)
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    if size == 0:
        print(f"No notes found for {args.repo}@{args.tag}", file=sys.stderr)
        return 1
    print(f"Updated release body and latest.json notes for {args.repo}@{args.tag} ({size} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
