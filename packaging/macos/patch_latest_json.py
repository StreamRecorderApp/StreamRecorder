#!/usr/bin/env python3
"""Añade la entrada darwin-aarch64-app a un latest.json del updater de Tauri.

El updater de macOS busca `{os}-{arch}-{bundle_type}`, es decir
`darwin-aarch64-app`, y si no está `darwin-aarch64`. El latest.json que genera
el CI solo trae Windows y Linux (macOS se compila a mano), así que la entrada
se añade después de firmar el .app.tar.gz.

Uso: python patch_latest_json.py <latest.json> <firma.sig> <url-del-tar.gz>
"""
import json
import pathlib
import sys

TARGETS = ("darwin-aarch64-app", "darwin-aarch64")


def patch(manifest: str, sig_path: str, url: str) -> dict:
    path = pathlib.Path(manifest)
    data = json.loads(path.read_text(encoding="utf-8"))
    signature = pathlib.Path(sig_path).read_text(encoding="utf-8").strip()
    platforms = data.setdefault("platforms", {})
    for target in TARGETS:
        platforms[target] = {"signature": signature, "url": url}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    data = patch(sys.argv[1], sys.argv[2], sys.argv[3])
    print(f"version {data.get('version')}: " + ", ".join(data.get("platforms", {})))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
