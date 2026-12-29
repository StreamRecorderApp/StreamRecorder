#!/usr/bin/env python3
"""Generate, sign and upload SHA256SUMS and SHA256SUMS.asc for a release.

The checksum list covers every downloadable asset in the release (installers, archives and
updater bundles) and ignores signatures and updater metadata. It can be run locally with an
imported GPG key or in CI with the GPG_PRIVATE_KEY secret.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_REPO = "StreamRecorderApp/StreamRecorder"
GPG_UID = "StreamRecorderApp <StreamRecorderApp@users.noreply.github.com>"
EXCLUDED_NAMES = {"latest.json", "SHA256SUMS", "SHA256SUMS.asc"}


def is_checksum_asset(name: str) -> bool:
    """Only real downloadable assets go into SHA256SUMS."""
    lower = name.lower()
    return name not in EXCLUDED_NAMES and not lower.endswith((".sig", ".asc"))


def _headers(token: str, extra: dict | None = None) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "StreamRecorderApp-release-checksums",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if extra:
        headers.update(extra)
    return headers


def _request(url: str, token: str, method: str = "GET", data: bytes | None = None,
             headers: dict | None = None) -> bytes:
    request = urllib.request.Request(url, data=data, method=method, headers=_headers(token, headers))
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = error.read().decode("utf-8", "replace")[:300]
        except OSError:
            pass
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


def _sha256_from_url(url: str, token: str) -> str:
    digest = hashlib.sha256()
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "StreamRecorderApp-release-checksums",
            "Accept": "application/octet-stream",
        },
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def checksum_asset_digest(asset: dict, token: str) -> str:
    """Return the lowercase SHA-256 of a release asset (uses API digest, fallback download)."""
    digest = str(asset.get("digest") or "")
    if digest.startswith("sha256:"):
        value = digest.split(":", 1)[1].strip().lower()
        if len(value) == 64:
            return value
    url = str(asset.get("browser_download_url") or "")
    if not url:
        raise RuntimeError(f"No digest or download URL for asset {asset.get('name')!r}")
    return _sha256_from_url(url, token)


def checksum_lines(release: dict, token: str) -> list[str]:
    """Build the SHA256SUMS lines, sorted by asset name like the historical releases."""
    assets = [
        asset for asset in (release.get("assets") or [])
        if is_checksum_asset(str(asset.get("name") or ""))
    ]
    assets.sort(key=lambda asset: str(asset.get("name") or ""))
    return [
        f"{checksum_asset_digest(asset, token)}  {asset['name']}"
        for asset in assets
    ]


def sign_checksums(content: str, gpg_key: str | None = None) -> tuple[bytes, bytes]:
    """Return (SHA256SUMS bytes, detached ASCII-armored signature bytes)."""
    if gpg_key and gpg_key.strip():
        subprocess.run(
            ["gpg", "--batch", "--yes", "--import"],
            input=gpg_key.encode("utf-8"),
            check=True,
            capture_output=True,
        )
    with tempfile.TemporaryDirectory() as tmp:
        sums_path = Path(tmp) / "SHA256SUMS"
        sig_path = Path(tmp) / "SHA256SUMS.asc"
        sums_path.write_bytes(content.encode("utf-8"))
        try:
            result = subprocess.run(
                [
                    "gpg", "--batch", "--yes", "--armor", "--detach-sign",
                    "--local-user", GPG_UID,
                    "--output", str(sig_path),
                    str(sums_path),
                ],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as error:
            raise RuntimeError("gpg is not installed") from error
        if result.returncode != 0 or not sig_path.exists():
            raise RuntimeError(f"gpg signing failed: {result.stderr.strip() or result.stdout.strip()}")
        verify = subprocess.run(
            ["gpg", "--batch", "--verify", str(sig_path), str(sums_path)],
            capture_output=True,
            text=True,
        )
        if verify.returncode != 0:
            raise RuntimeError(f"gpg verification failed: {verify.stderr.strip()}")
        return sums_path.read_bytes(), sig_path.read_bytes()


def upload_asset(repo: str, release: dict, name: str, content: bytes,
                 content_type: str, token: str) -> None:
    """Replace an existing asset with the same name and upload the new content."""
    for asset in release.get("assets") or []:
        if asset.get("name") == name and asset.get("id") is not None:
            _request(
                f"https://api.github.com/repos/{repo}/releases/assets/{asset['id']}",
                token,
                method="DELETE",
            )
    upload_url = (
        f"https://uploads.github.com/repos/{repo}/releases/{release['id']}/assets"
        f"?name={urllib.parse.quote(name)}"
    )
    _request(
        upload_url,
        token,
        method="POST",
        data=content,
        headers={"Content-Type": content_type, "Accept": "application/vnd.github+json"},
    )


def update_release_checksums(repo: str, tag: str, token: str, gpg_key: str | None = None) -> int:
    release = _get_release(repo, tag, token)
    lines = checksum_lines(release, token)
    if not lines:
        raise RuntimeError(f"Release {tag} has no downloadable assets")
    content = "\n".join(lines) + "\n"
    sums, signature = sign_checksums(content, gpg_key)
    upload_asset(repo, release, "SHA256SUMS", sums, "text/plain", token)
    upload_asset(repo, release, "SHA256SUMS.asc", signature, "application/pgp-signature", token)
    return len(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Update SHA256SUMS and SHA256SUMS.asc for a release.")
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub repository (default: {DEFAULT_REPO})")
    parser.add_argument("--tag", required=True, help="Release tag, for example 0.14.7")
    parser.add_argument("--token", default=None, help="GitHub token (default: GH_TOKEN or GITHUB_TOKEN)")
    args = parser.parse_args(argv)
    token = args.token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("A GitHub token is required (--token, GH_TOKEN or GITHUB_TOKEN)", file=sys.stderr)
        return 2
    try:
        count = update_release_checksums(args.repo, args.tag, token, os.environ.get("GPG_PRIVATE_KEY"))
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Updated SHA256SUMS and SHA256SUMS.asc for {args.repo}@{args.tag} ({count} assets)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
