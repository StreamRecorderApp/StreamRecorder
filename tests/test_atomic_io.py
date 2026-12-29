import errno
import json
import os

import pytest

from core.atomic_io import replace_with_retry, write_json_atomic


def test_replace_with_retry_reintenta_bloqueo_de_windows(tmp_path, monkeypatch):
    src = tmp_path / "origen.tmp"
    dst = tmp_path / "destino.json"
    src.write_text("contenido", encoding="utf-8")

    calls = []
    real_replace = os.replace

    def flaky_replace(a, b):
        calls.append((a, b))
        if len(calls) <= 2:
            raise PermissionError(errno.EACCES, "bloqueado por otro proceso")
        return real_replace(a, b)

    monkeypatch.setattr(os, "replace", flaky_replace)
    replace_with_retry(src, dst, attempts=5, base_delay=0)

    assert len(calls) == 3
    assert dst.read_text(encoding="utf-8") == "contenido"
    assert not src.exists()


def test_replace_with_retry_no_reintenta_error_no_transitorio(tmp_path, monkeypatch):
    src = tmp_path / "origen.tmp"
    dst = tmp_path / "destino.json"
    src.write_text("x", encoding="utf-8")
    calls = []

    def missing(a, b):
        calls.append((a, b))
        raise FileNotFoundError(errno.ENOENT, "no existe")

    monkeypatch.setattr(os, "replace", missing)
    with pytest.raises(FileNotFoundError):
        replace_with_retry(src, dst, attempts=5, base_delay=0)
    assert len(calls) == 1


def test_write_json_atomic_publica_y_limpia_temporales(tmp_path, monkeypatch):
    dst = tmp_path / ".render_candidates.json"
    monkeypatch.setattr("core.atomic_io.time.sleep", lambda _s: None)
    real_replace = os.replace
    attempts = {"n": 0}

    def flaky_replace(a, b):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise PermissionError(errno.EACCES, "lector temporal")
        return real_replace(a, b)

    monkeypatch.setattr(os, "replace", flaky_replace)
    write_json_atomic(dst, [{"path": "video.mp4", "duration": 12.5}], indent=1)

    assert json.loads(dst.read_text(encoding="utf-8")) == [
        {"path": "video.mp4", "duration": 12.5}
    ]
    assert attempts["n"] == 2
    assert list(tmp_path.glob("*.tmp")) == []
