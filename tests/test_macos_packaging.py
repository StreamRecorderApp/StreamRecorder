"""Empaquetado macOS: el motor debe conservar el permiso de ejecución en el updater."""
import importlib.util
import io
from pathlib import Path
import stat
import tarfile
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _archive_module():
    path = ROOT / "packaging" / "macos" / "make_updater_archive.py"
    spec = importlib.util.spec_from_file_location("make_updater_archive", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _verify_archive_module():
    path = ROOT / "packaging" / "macos" / "verify_updater_archive.py"
    spec = importlib.util.spec_from_file_location("verify_updater_archive", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _tar(path: Path, engine_mode: int) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, mode, data in (
            ("StreamRecorder.app/Contents/MacOS/streamrecorder", 0o755, b"app"),
            ("StreamRecorder.app/Contents/MacOS/StreamRecorderEngine", engine_mode, b"engine"),
        ):
            info = tarfile.TarInfo(name)
            info.mode = mode
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def _zip(path: Path, engine_mode: int) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, mode, data in (
            ("StreamRecorder.app/Contents/MacOS/streamrecorder", 0o755, b"app"),
            ("StreamRecorder.app/Contents/MacOS/StreamRecorderEngine", engine_mode, b"engine"),
        ):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | mode) << 16
            zf.writestr(info, data)
    return path


def test_updater_archive_conserva_permiso_de_ejecucion(tmp_path):
    mod = _archive_module()
    zip_path = _zip(tmp_path / "app.zip", 0o755)
    out = tmp_path / "app.tar.gz"
    mod.make_archive(str(zip_path), str(out))
    with tarfile.open(out) as tar:
        modes = {m.name.rsplit("/", 1)[-1]: m.mode for m in tar.getmembers()}
    assert modes["StreamRecorderEngine"] & 0o111
    assert modes["streamrecorder"] & 0o111


def test_updater_archive_rechaza_motor_sin_permiso_de_ejecucion(tmp_path):
    mod = _archive_module()
    zip_path = _zip(tmp_path / "app.zip", 0o644)
    out = tmp_path / "app.tar.gz"
    with pytest.raises(SystemExit):
        mod.make_archive(str(zip_path), str(out))


def test_verify_updater_archive_acepta_y_rechaza_binarios_sin_permiso(tmp_path):
    mod = _verify_archive_module()
    good = _tar(tmp_path / "good.app.tar.gz", 0o755)
    assert mod.check_archive(str(good)) == []
    bad = _tar(tmp_path / "bad.app.tar.gz", 0o644)
    assert mod.check_archive(str(bad)) == [
        "StreamRecorder.app/Contents/MacOS/StreamRecorderEngine"
    ]


def test_build_mac_fuerza_y_verifica_permisos_del_motor():
    text = (ROOT / "packaging" / "macos" / "build.sh").read_text(encoding="utf-8")
    assert 'chmod +x "app/src-tauri/binaries/StreamRecorderEngine-$TRIPLE"' in text
    assert "El motor StreamRecorderEngine no tiene permiso de ejecución." in text
    assert "no tiene permiso de ejecución en el zip" in text
    assert "pierde el permiso de ejecución del motor" in text
    assert 'packaging/macos/verify_updater_archive.py" "$tarball"' in text
    assert "no tiene permiso de ejecución en el .app.tar.gz" in text
