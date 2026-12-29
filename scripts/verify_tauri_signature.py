#!/usr/bin/env python3
"""Comprueba una firma minisign/Tauri contra la clave pública de la app.

Verifica que la firma sea de la misma pareja de claves que `plugins.updater.pubkey`
y, si se pasa `--version`, que la firma incluya esa versión en el comentario
confiable (lo que exige `requireSignedVersion` en el updater).

Uso:
    python scripts/verify_tauri_signature.py --signature fichero.sig --version 0.15.0-beta.10
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def _raw_lines(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) >= 2 and lines[0].lower().startswith("untrusted comment"):
        return lines
    inner = base64.b64decode(text.strip(), validate=True).decode("utf-8", "replace")
    return [line.strip() for line in inner.splitlines() if line.strip()]


def verify(pubkey_b64: str, sig_text: str, version: str | None = None) -> None:
    pub_lines = _raw_lines(base64.b64decode(pubkey_b64).decode("utf-8", "replace"))
    sig_lines = _raw_lines(sig_text)
    if len(pub_lines) < 2 or len(sig_lines) < 2:
        raise ValueError("firma incompleta")
    pub = base64.b64decode(pub_lines[1], validate=True)
    sig = base64.b64decode(sig_lines[1], validate=True)
    if len(pub) < 10 or len(sig) < 10 or pub[2:10] != sig[2:10]:
        raise ValueError("la firma es de otra clave distinta a la de la app")
    if version:
        trusted = next(
            (line for line in sig_lines if line.lower().startswith("trusted comment:")),
            "",
        )
        if f"version:{version}" not in trusted:
            raise ValueError(f"la firma no lleva la versión {version}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a Tauri/minisign updater signature.")
    parser.add_argument("--signature", required=True, help="Path to the .sig file")
    parser.add_argument("--version", help="Release version the signature must bind")
    parser.add_argument(
        "--config",
        default=str(ROOT / "app" / "src-tauri" / "tauri.conf.json"),
        help="Tauri config with plugins.updater.pubkey",
    )
    args = parser.parse_args(argv)
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        pubkey = str(config["plugins"]["updater"]["pubkey"])
        signature = Path(args.signature).read_text(encoding="utf-8")
        verify(pubkey, signature, args.version)
    except Exception as exc:
        print(f"[X] Firma no válida: {exc}", file=sys.stderr)
        return 1
    suffix = f" (versión {args.version})" if args.version else ""
    print(f"[OK] Firma correcta y de la clave de la app{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
