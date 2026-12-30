#!/usr/bin/env python3
"""Comprueba una firma minisign/Tauri contra la clave pública de la app.

Verifica criptográficamente la firma Ed25519 de minisign (el comentario
confiable y, si se da el fichero firmado, su contenido) contra
`plugins.updater.pubkey` y, si se pasa `--version`, que el campo `version:`
del comentario confiable sea exactamente esa versión (lo que exige
`requireSignedVersion` en el updater).

No usa dependencias externas: Ed25519 y blake2b van con la biblioteca estándar.

Uso:
    python scripts/verify_tauri_signature.py --signature fichero.sig --version 0.15.0-beta.11
    python scripts/verify_tauri_signature.py --signature fichero.sig --file fichero --version 0.15.0-beta.11
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent

_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)
_ALG_LEGACY = b"Ed"
_ALG_PREHASHED = b"ED"
_TRUSTED_PREFIX = "trusted comment: "


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = (4 * pow(5, _P - 2, _P)) % _P
_BX = _xrecover(_BY)
_B = (_BX, _BY, 1, (_BX * _BY) % _P)


def _add(p1: tuple[int, int, int, int], p2: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % _P
    b = ((y1 + x1) * (y2 + x2)) % _P
    c = (t1 * 2 * _D * t2) % _P
    dd = (z1 * 2 * z2) % _P
    e = (b - a) % _P
    f = (dd - c) % _P
    g = (dd + c) % _P
    h = (b + a) % _P
    return ((e * f) % _P, (g * h) % _P, (f * g) % _P, (e * h) % _P)


def _mul(point: tuple[int, int, int, int], scalar: int) -> tuple[int, int, int, int]:
    result = (0, 1, 1, 0)
    addend = point
    while scalar > 0:
        if scalar & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        scalar >>= 1
    return result


def _decode_point(enc: bytes) -> tuple[int, int, int, int]:
    if len(enc) != 32:
        raise ValueError("punto Ed25519 no válido")
    raw = int.from_bytes(enc, "little")
    sign = raw >> 255
    y = raw & ((1 << 255) - 1)
    if y >= _P:
        raise ValueError("punto Ed25519 no válido")
    x = _xrecover(y)
    if (x & 1) != sign:
        x = _P - x
    if (-x * x + y * y - 1 - _D * x * x * y * y) % _P != 0:
        raise ValueError("punto Ed25519 no válido")
    return (x, y, 1, (x * y) % _P)


def _same_point(p1: tuple[int, int, int, int], p2: tuple[int, int, int, int]) -> bool:
    x1, y1, z1, _ = p1
    x2, y2, z2, _ = p2
    return (x1 * z2 - x2 * z1) % _P == 0 and (y1 * z2 - y2 * z1) % _P == 0


def _is_small_order(point: tuple[int, int, int, int]) -> bool:
    """True si el punto es de orden 1, 2, 4 u 8 (torsión de Ed25519)."""
    return _same_point(_mul(point, 8), (0, 1, 1, 0))


def _ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    if len(public_key) != 32 or len(signature) != 64:
        return False
    try:
        key_point = _decode_point(public_key)
        r_point = _decode_point(signature[:32])
    except ValueError:
        return False
    if _is_small_order(key_point) or _is_small_order(r_point):
        return False
    scalar = int.from_bytes(signature[32:], "little")
    if scalar >= _L:
        return False
    challenge = int.from_bytes(
        hashlib.sha512(signature[:32] + public_key + message).digest(), "little"
    ) % _L
    return _same_point(_mul(_B, scalar), _add(r_point, _mul(key_point, challenge)))


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _public_key_lines(pubkey_b64: str) -> list[str]:
    raw = pubkey_b64.strip()
    decoded = ""
    try:
        decoded = base64.b64decode(raw, validate=True).decode("utf-8", "replace")
    except Exception:
        pass
    lines = _lines(decoded if "untrusted comment" in decoded else raw)
    if len(lines) < 2:
        raise ValueError("clave pública incompleta")
    return lines


def _signature_lines(sig_text: str) -> list[str]:
    text = sig_text.strip()
    lines = _lines(text)
    if len(lines) >= 4 and lines[2].startswith(_TRUSTED_PREFIX):
        return lines
    try:
        decoded = base64.b64decode(text, validate=True).decode("utf-8", "replace")
    except Exception as exc:
        raise ValueError("la firma no es base64 válido") from exc
    lines = _lines(decoded)
    if len(lines) < 4 or not lines[2].startswith(_TRUSTED_PREFIX):
        raise ValueError("firma incompleta")
    return lines


def _parse_public_key(pubkey_b64: str) -> tuple[bytes, bytes]:
    lines = _public_key_lines(pubkey_b64)
    try:
        blob = base64.b64decode(lines[1], validate=True)
    except Exception as exc:
        raise ValueError("clave pública no es base64 válido") from exc
    if len(blob) != 42:
        raise ValueError("clave pública con longitud no válida")
    if blob[:2] not in (_ALG_LEGACY, _ALG_PREHASHED):
        raise ValueError("algoritmo de clave no soportado")
    return blob[2:10], blob[10:42]


def _parse_signature(sig_text: str) -> tuple[bytes, bytes, bytes, str, bytes]:
    lines = _signature_lines(sig_text)
    try:
        blob = base64.b64decode(lines[1], validate=True)
        global_sig = base64.b64decode(lines[3], validate=True)
    except Exception as exc:
        raise ValueError("firma no es base64 válido") from exc
    if len(blob) < 10 or len(global_sig) != 64:
        raise ValueError("firma incompleta")
    algorithm, key_id, signature = blob[:2], blob[2:10], blob[10:]
    if algorithm not in (_ALG_LEGACY, _ALG_PREHASHED):
        raise ValueError("algoritmo de firma no soportado")
    if len(signature) != 64:
        raise ValueError("firma incompleta")
    trusted = lines[2][len(_TRUSTED_PREFIX):]
    return key_id, algorithm, signature, trusted, global_sig


def verify(
    pubkey_b64: str,
    sig_text: str,
    version: str | None = None,
    data: bytes | None = None,
) -> None:
    """Lanza ValueError si la firma no es válida, no es de la clave o no lleva la versión."""
    key_id, public_key = _parse_public_key(pubkey_b64)
    sig_key_id, algorithm, signature, trusted, global_sig = _parse_signature(sig_text)
    if sig_key_id != key_id:
        raise ValueError("la firma es de otra clave distinta a la de la app")
    # La firma global cubre el comentario confiable; hasta que valida no se puede creer.
    if not _ed25519_verify(public_key, signature + trusted.encode("utf-8"), global_sig):
        raise ValueError("la firma no es válida (comentario confiable manipulado o firma inventada)")
    if data is not None:
        message = hashlib.blake2b(data, digest_size=64).digest() if algorithm == _ALG_PREHASHED else data
        if not _ed25519_verify(public_key, message, signature):
            raise ValueError("la firma no es válida para este fichero")
    if version:
        fields = trusted.split("\t")
        signed = next((field[len("version:"):] for field in fields if field.startswith("version:")), None)
        if signed is None:
            raise ValueError(f"la firma no lleva la versión {version}")
        if signed != version:
            raise ValueError(f"la firma es de la versión {signed}, no de {version}")


def _artifact_for(sig_path: Path, explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ValueError(f"no existe el fichero firmado: {explicit}")
        return path
    text = str(sig_path)
    if text.endswith(".sig"):
        candidate = Path(text[:-4])
        if candidate.is_file():
            return candidate
    raise ValueError(
        f"no se encontró el fichero firmado de {sig_path.name}; usa --file para indicarlo"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a Tauri/minisign updater signature.")
    parser.add_argument("--signature", required=True, help="Path to the .sig file")
    parser.add_argument("--file", help="Signed artifact (defaults to the .sig path without extension)")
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
        artifact = _artifact_for(Path(args.signature), args.file)
        verify(pubkey, signature, args.version, artifact.read_bytes())
    except Exception as exc:
        print(f"[X] Firma no válida: {exc}", file=sys.stderr)
        return 1
    suffix = f" (versión {args.version})" if args.version else ""
    print(f"[OK] Firma correcta y de la clave de la app{suffix}; fichero verificado: {artifact}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
