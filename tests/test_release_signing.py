"""Comprobaciones de la firma del updater (clave correcta y versión firmada)."""
import base64

import pytest

from scripts import verify_tauri_signature as vs


def _key_blob(key_id: bytes) -> str:
    raw = bytes([0x45, 0x64]) + key_id + b"0" * 32
    return base64.b64encode(raw).decode()


def _plain(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _pubkey(key_id: bytes) -> str:
    return _plain(f"untrusted comment: minisign public key: TEST\n{_key_blob(key_id)}\n")


def _sig(key_id: bytes, trusted: str, wrapped: bool = False) -> str:
    inner = (
        "untrusted comment: signature from tauri secret key\n"
        f"{_key_blob(key_id)}\n"
        f"trusted comment: {trusted}\n"
        f"{_key_blob(key_id)}\n"
    )
    return _plain(inner) if wrapped else inner


def test_firma_valida_con_version_y_clave_correcta():
    key_id = b"12345678"
    pub = _pubkey(key_id)
    sig = _sig(key_id, "timestamp:1\tfile:x\tversion:0.15.0-beta.10", wrapped=True)
    vs.verify(pub, sig, "0.15.0-beta.10")


def test_firma_rechaza_version_distinta_o_ausente():
    key_id = b"12345678"
    pub = _pubkey(key_id)
    with pytest.raises(ValueError, match="versión"):
        vs.verify(pub, _sig(key_id, "timestamp:1\tfile:x"), "0.15.0-beta.10")
    with pytest.raises(ValueError, match="versión"):
        vs.verify(pub, _sig(key_id, "timestamp:1\tfile:x\tversion:0.15.0-beta.9"), "0.15.0-beta.10")


def test_firma_rechaza_otra_clave():
    pub = _pubkey(b"12345678")
    sig = _sig(b"abcdefgh", "timestamp:1\tversion:0.15.0-beta.10")
    with pytest.raises(ValueError, match="otra clave"):
        vs.verify(pub, sig, "0.15.0-beta.10")


def test_config_de_la_app_exige_version_firmada():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    cfg = json.loads((root / "app/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    assert cfg["plugins"]["updater"]["requireSignedVersion"] is True
