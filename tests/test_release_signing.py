"""Comprobaciones de la firma del updater (clave correcta y versión firmada).

La verificación es criptográfica de verdad: Ed25519 sobre el contenido (o su
blake2b-512 si la firma es pre-hasheada) y sobre el comentario confiable.
Los vectores de prueba son firmas reales de `tauri signer sign` con una clave
de prueba y con la clave de la app (release 0.15.0-beta.11).
"""
import base64
import json
from pathlib import Path

import pytest

from scripts import verify_tauri_signature as vs

ROOT = Path(__file__).resolve().parents[1]

# Clave de prueba (tauri signer generate) y firma de "payload" con
# `tauri signer sign --app-version 0.15.0-beta.11`.
TEST_PUB = (
    "dW50cnVzdGVkIGNvbW1lbnQ6IG1pbmlzaWduIHB1YmxpYyBrZXk6IERGNEFGRkQwOUQxMzVDODQK"
    "UldTRVhCT2QwUDlLMzVHOERMbjk2UHIxRWt6cGoyZXBtMUlqSml0NWRFbnB0T2RPQTVtL3RaS1EK"
)
TEST_SIG = (
    "dW50cnVzdGVkIGNvbW1lbnQ6IHNpZ25hdHVyZSBmcm9tIHRhdXJpIHNlY3JldCBrZXkKUlVTRVhCT2Qw"
    "UDlLMzJXU2ZpbGFRVm03TjJqREtDYXR5SDVsb0x6UEMyc0YwZThWWDVENTNhMlJPTkxkOWd1NGNZdkph"
    "SW5mV0Z6WGRKdzVRbml0Q09kVXIwczFkUzY5SWdRPQp0cnVzdGVkIGNvbW1lbnQ6IHRpbWVzdGFtcDox"
    "Nzk4NjU3NjYzCWZpbGU6aDAxX2FwcC5leGUJdmVyc2lvbjowLjE1LjAtYmV0YS4xMQpBSFE5T080VDlx"
    "YUw1L2VpYlN2M0c4N1BybkNlK3VWL1UzeEh2dDJJTmdIM1N0T3pxcnhoTFR4V0wzOHVlVy85VXNOek9p"
    "K21EK3JtRTJEZmR6QnhCdz09Cg=="
)
TEST_DATA = b"payload"

# Firma de la misma clave sin --app-version (el updater la rechaza con
# requireSignedVersion).
TEST_SIG_NO_VERSION = (
    "dW50cnVzdGVkIGNvbW1lbnQ6IHNpZ25hdHVyZSBmcm9tIHRhdXJpIHNlY3JldCBrZXkKUlVTRVhCT2Qw"
    "UDlLMzgzUFBBTTFyRkgzR2hRV0hpOE1UTWVmdHpKNUpJK2JSMXlPYVY4QkgvL0k4YU5CTlBtd21OVm1R"
    "YS9MREVkSVlMeUx4K01UUnA5NmVmUWkzYy9XVlFFPQp0cnVzdGVkIGNvbW1lbnQ6IHRpbWVzdGFtcDox"
    "Nzk4NjU4NjEzCWZpbGU6aDAxX2FwcC5leGUKWGRwZ2poOGp2SFV4QUZTaHBOR2lWb1VUTEsvUHdUY3V3"
    "Wjhlc2hwNkJxNEJtTjdPQ1h3Y29HaHAzTlhsWElDdnJwSGR4SmhUWmQ2M0lkVjZneEhHRFE9PQo="
)

# Clave pública real de la app y firmas reales del release 0.15.0-beta.11
# (latest.json / assets del release), sin el artefacto firmado.
APP_PUB = json.loads(
    (ROOT / "app/src-tauri/tauri.conf.json").read_text(encoding="utf-8")
)["plugins"]["updater"]["pubkey"]
RELEASE_SIG_TAR = (
    "dW50cnVzdGVkIGNvbW1lbnQ6IHNpZ25hdHVyZSBmcm9tIHRhdXJpIHNlY3JldCBrZXkKUlVSVHJSaVZ6"
    "bkhnM3lkUy9JOHIzbm41aWVQYnA1cmIzb3p4RWRiMndkUVdDWE45WEZ4NEI3ano3OWx5M1JVUm1ZY09i"
    "S20zcnk1U2FJNDR3bXcwQ0p3aDhaSGJVdk5nTmcwPQp0cnVzdGVkIGNvbW1lbnQ6IHRpbWVzdGFtcDox"
    "Nzk4NTk1MDk5CWZpbGU6U3RyZWFtUmVjb3JkZXJfYWFyY2g2NC5hcHAudGFyLmd6CXZlcnNpb246MC4x"
    "NS4wLWJldGEuMTEKU2JySDFGOGNyQVpVK1pFS0ZhY1RsYVpkQmdmalppb1NxbHZRcHZMNEF5VGZjSm5D"
    "cStsYmhENkwrUFFYUmIzZVc2UTZmVVNIZEx5WEpNaTNEdi9QQ1E9PQo="
)
RELEASE_SIG_EXE = (
    "dW50cnVzdGVkIGNvbW1lbnQ6IHNpZ25hdHVyZSBmcm9tIHRhdXJpIHNlY3JldCBrZXkKUlVSVHJSaVZ6"
    "bkhnM3hITFRpbFNmVE1qeDFDMk1aZUJyRmNjR3lueVNpcWRQK3ZId1lkejV2UzhxRk1CbVZHUWxOK1NR"
    "MlAxR2t6cGp2Q0tWcW5sb2YwWW50ejhNWGpUTmdZPQp0cnVzdGVkIGNvbW1lbnQ6IHRpbWVzdGFtcDox"
    "Nzk4NTk0MjYyCWZpbGU6U3RyZWFtUmVjb3JkZXJfMC4xNS4wLWJldGEuMTFfeDY0LXNldHVwLmV4ZQl2"
    "ZXJzaW9uOjAuMTUuMC1iZXRhLjExCldrc3QwTzhKeDgyT2FTU0NhZzdyQzhxMWgzeWR2d1BkeFV4U2xO"
    "aC95UU90WGpPUk5pYmJ3Y1VFU01TZnkyRFBYV3ZibzZnYmFjQVNRYjI2RXlqVEF3PT0K"
)


def _decode_sig_lines(sig_b64: str) -> list[str]:
    return base64.b64decode(sig_b64.strip()).decode("utf-8").splitlines()


def _encode_sig_lines(lines: list[str]) -> str:
    return base64.b64encode("\n".join(lines).encode("utf-8")).decode("ascii")


def test_firma_real_valida_con_version_y_fichero():
    vs.verify(TEST_PUB, TEST_SIG, "0.15.0-beta.11", TEST_DATA)


def test_la_version_se_compara_como_campo_exacto():
    with pytest.raises(ValueError, match="versión"):
        vs.verify(TEST_PUB, TEST_SIG, "0.15.0-beta.1", TEST_DATA)
    with pytest.raises(ValueError, match="versión"):
        vs.verify(TEST_PUB, TEST_SIG, "0.15.0-beta.110", TEST_DATA)


def test_firma_sin_version_la_rechaza_el_updater_con_require_signed_version():
    vs.verify(TEST_PUB, TEST_SIG_NO_VERSION)  # sin exigir versión sí es válida
    with pytest.raises(ValueError, match="versión"):
        vs.verify(TEST_PUB, TEST_SIG_NO_VERSION, "0.15.0-beta.11", TEST_DATA)


def test_firma_inventada_con_el_mismo_key_id_no_pasa():
    lines = _decode_sig_lines(TEST_SIG)
    blob = bytearray(base64.b64decode(lines[1]))
    blob[20] ^= 1
    lines[1] = base64.b64encode(bytes(blob)).decode()
    with pytest.raises(ValueError, match="firma no es válida"):
        vs.verify(TEST_PUB, _encode_sig_lines(lines), "0.15.0-beta.11", TEST_DATA)


def test_comentario_confiable_manipulado_no_pasa():
    lines = _decode_sig_lines(TEST_SIG)
    lines[2] = lines[2].replace("version:0.15.0-beta.11", "version:0.15.0-beta.10")
    with pytest.raises(ValueError, match="firma no es válida"):
        vs.verify(TEST_PUB, _encode_sig_lines(lines), "0.15.0-beta.10", TEST_DATA)


def test_fichero_distinto_no_pasa():
    with pytest.raises(ValueError, match="fichero"):
        vs.verify(TEST_PUB, TEST_SIG, "0.15.0-beta.11", b"otro contenido")


def test_clave_distinta_no_pasa():
    with pytest.raises(ValueError, match="otra clave"):
        vs.verify(APP_PUB, TEST_SIG, "0.15.0-beta.11", TEST_DATA)


def test_firmas_reales_del_release_0_15_0_beta_11():
    for sig in (RELEASE_SIG_TAR, RELEASE_SIG_EXE):
        vs.verify(APP_PUB, sig, "0.15.0-beta.11")
        with pytest.raises(ValueError, match="versión"):
            vs.verify(APP_PUB, sig, "0.15.0-beta.1")


_SMALL_ORDER_ENCODINGS = [
    "0100000000000000000000000000000000000000000000000000000000000000",  # order 1
    "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",  # order 2
    "0000000000000000000000000000000000000000000000000000000000000000",  # order 4
    "0000000000000000000000000000000000000000000000000000000000000080",  # order 4
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",  # order 8
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",  # order 8
]


def test_clave_publica_de_orden_pequeno_no_valida_firma_forjada():
    # R = B, S = 1 cumple [S]B = R + [h]A con cualquier A de orden 1 (identidad)
    # y mensaje, así que sin rechazar puntos de orden pequeño la firma pasa.
    base_encoded = bytes.fromhex("58" + "66" * 31)
    forged = base_encoded + (1).to_bytes(32, "little")
    for enc in _SMALL_ORDER_ENCODINGS:
        pubkey = bytes.fromhex(enc)
        assert not vs._ed25519_verify(pubkey, b"m", forged), enc


def test_clave_publica_real_rechaza_r_de_orden_pequeno():
    _, app_key = vs._parse_public_key(APP_PUB)
    identity = bytes.fromhex(_SMALL_ORDER_ENCODINGS[0])
    sig = identity + (0).to_bytes(32, "little")
    assert not vs._ed25519_verify(app_key, b"m", sig)


def test_cli_rechaza_firma_real_con_version_prefijo(tmp_path):
    sig_path = tmp_path / "app.tar.gz.sig"
    sig_path.write_text(RELEASE_SIG_TAR, encoding="utf-8")
    artifact = tmp_path / "app.tar.gz"
    artifact.write_bytes(b"no es el artefacto real")
    assert vs.main(["--signature", str(sig_path), "--file", str(artifact), "--version", "0.15.0-beta.11"]) == 1
    # Sin --file, el CLI debe exigir el artefacto que acompaña al .sig en vez de "validar" la firma a solas.
    sig_only = tmp_path / "suelta.sig"
    sig_only.write_text(RELEASE_SIG_TAR, encoding="utf-8")
    assert vs.main(["--signature", str(sig_only), "--version", "0.15.0-beta.11"]) == 1


def test_cli_acepta_firma_real_cuando_el_artefacto_existe(tmp_path):
    artifact = tmp_path / "h01_app.exe"
    artifact.write_bytes(TEST_DATA)
    sig_path = tmp_path / "h01_app.exe.sig"
    sig_path.write_text(base64.b64decode(TEST_SIG).decode("utf-8"), encoding="utf-8")
    cfg = tmp_path / "tauri.conf.json"
    cfg.write_text(
        json.dumps({"plugins": {"updater": {"pubkey": TEST_PUB}}}), encoding="utf-8"
    )
    assert vs.main(
        ["--signature", str(sig_path), "--version", "0.15.0-beta.11", "--config", str(cfg)]
    ) == 0


def _sign_windows_steps() -> list[dict]:
    import yaml

    data = yaml.safe_load(
        (ROOT / ".github/workflows/sign-windows.yml").read_text(encoding="utf-8")
    )
    return data["jobs"]["sign"]["steps"]


def _step_run(step: dict) -> str:
    return str(step.get("run", ""))


def test_sign_windows_ata_la_firma_a_la_version_y_la_revalida():
    steps = _sign_windows_steps()
    sign_command = 'tauri signer sign --app-version "$TAG"'
    sign_idx = next(
        (i for i, step in enumerate(steps) if sign_command in _step_run(step)), None
    )
    assert sign_idx is not None, 'sign-windows.yml firma sin --app-version "$TAG"'
    script = _step_run(steps[sign_idx])
    verify_line = next(
        (
            line.strip()
            for line in script.splitlines()
            if "scripts/verify_tauri_signature.py" in line
        ),
        "",
    )
    # $SIG solo existe en este step: la verificación debe ir aquí, no en otro.
    assert verify_line, "sign-windows.yml no revalida la firma regenerada en el mismo step"
    assert '--signature "$SIG"' in verify_line, "la verificación no usa la firma generada"
    assert '--version "$TAG"' in verify_line, "la verificación no compara con el tag"
    verify_idx = script.index(verify_line)
    assert verify_idx > script.index(sign_command), "la verificación debe ir después de firmar"
    # La firma debe verificarse antes de subirla al release o de tocar latest.json.
    for marker in ("gh release upload", "latest.json"):
        used_before = [
            i
            for i, step in enumerate(steps)
            if (pos := _step_run(step).find(marker)) != -1
            and (i < sign_idx or (i == sign_idx and pos < verify_idx))
        ]
        assert not used_before, f"se usa {marker} antes de verificar la firma"


def test_config_de_la_app_exige_version_firmada():
    cfg = json.loads((ROOT / "app/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    assert cfg["plugins"]["updater"]["requireSignedVersion"] is True
