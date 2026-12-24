import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace

from core import compress as compress_mod
from core import filenames
from core.compress import LibraryCompressor

NAME = "Modelo-Chaturbate-2026-12-14T12_00_00+01_00.mp4"


def _mgr(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(data={
        "paths": {"output_dir": str(tmp_path), "temp_dir": str(tmp_path / "tmp"),
                  "ffmpeg_path": "ffmpeg"},
        "settings": {"video_codec": "h264", "nvenc_cq": 23, "nvenc_preset": "p4"},
    })


class FakeProc:
    def __init__(self, code: int = 0):
        self.returncode = code

    async def communicate(self):
        return b"", b""


def _old(path: Path, mb: int = 100) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * (mb * 1024 * 1024))
    old = 1_700_000_000
    os.utime(path, (old, old))
    return path


def test_plan_filters(tmp_path):
    big = _old(tmp_path / "Modelo" / NAME)
    _old(tmp_path / "Modelo" / "Peque-Chaturbate-2026-12-14T12_00_00+01_00.mp4", mb=1)  # pequeño
    recent = _old(tmp_path / "Modelo" / "Nuevo-Chaturbate-2026-12-14T12_00_00+01_00.mp4")
    os.utime(recent, None)  # recién modificado
    _old(tmp_path / "Modelo" / "hola.mp4")  # no es una grabación
    protected = _old(tmp_path / "Modelo" / "Espera-Chaturbate-2026-12-14T12_00_00+01_00.mp4")
    tmp = tmp_path / "tmp"
    tmp.mkdir(exist_ok=True)
    (tmp / ".render_candidates.json").write_text(json.dumps([{"path": str(protected)}]))

    comp = LibraryCompressor(_mgr(tmp_path))
    plan = comp.plan(older_than_days=1, min_mb=50)
    assert plan == [big]


def test_plan_accepts_custom_names_from_index(tmp_path):
    custom = _old(tmp_path / "Modelo" / "STRIPCHAT_[Modelo]_[2026-12-14T12_00_00+01_00].mp4")
    _old(tmp_path / "Modelo" / "sin indice.mp4")  # no es un video de la app
    filenames.register_output(tmp_path, custom, model="stripchat::modelo", start=1.0,
                              username="Modelo", platform="Stripchat")
    comp = LibraryCompressor(_mgr(tmp_path))
    assert comp.plan(older_than_days=1, min_mb=50) == [custom]


def test_plan_with_explicit_paths(tmp_path):
    one = _old(tmp_path / "Modelo" / NAME, mb=1)
    _old(tmp_path / "Modelo" / "Otra-Chaturbate-2026-12-14T12_00_00+01_00.mp4", mb=1)
    comp = LibraryCompressor(_mgr(tmp_path))
    assert comp.plan(ps=[f"Modelo/{NAME}"]) == [one]
    # una ruta que se sale de la carpeta de grabaciones se ignora
    assert comp.plan(ps=["../fuera.mp4"]) == []


def test_compress_replaces_only_when_smaller(tmp_path, monkeypatch):
    comp = LibraryCompressor(_mgr(tmp_path))
    src = tmp_path / NAME
    src.write_bytes(b"x" * 1000)

    async def fake_exec(*args, **kwargs):
        Path(args[-1]).write_bytes(b"y" * 400)
        return FakeProc()

    async def same_duration(self, path):
        return 10.0

    monkeypatch.setattr(compress_mod.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(LibraryCompressor, "_duration", same_duration)
    saved = asyncio.run(comp._compress(src, "hevc_nvenc", [], "p4", 23))
    assert saved == 600
    assert src.read_bytes() == b"y" * 400


def test_compress_decodifica_en_la_gpu_y_reintenta_con_el_procesador(tmp_path, monkeypatch):
    """Con GPU se decodifica en la gráfica; si falla, se repite sin ella y se apunta el fallo."""
    comp = LibraryCompressor(_mgr(tmp_path))
    src = tmp_path / NAME
    src.write_bytes(b"x" * 1000)
    llamadas = []

    async def fake_exec(*args, **kwargs):
        llamadas.append(list(args))
        if "-hwaccel" in args:  # este archivo no lo puede decodificar la GPU
            Path(args[-1]).write_bytes(b"")
            return FakeProc(1)
        Path(args[-1]).write_bytes(b"y" * 400)
        return FakeProc(0)

    async def same_duration(self, path):
        return 10.0

    fallos = []
    monkeypatch.setattr(compress_mod.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(LibraryCompressor, "_duration", same_duration)
    monkeypatch.setattr(compress_mod.hwaccel, "decode_args", lambda *a, **k: ["-hwaccel", "cuda"])
    monkeypatch.setattr(compress_mod.hwaccel, "disable", fallos.append)

    saved = asyncio.run(comp._compress(src, "hevc_nvenc", [], "p4", 23))

    assert saved == 600
    assert len(llamadas) == 2
    assert "-hwaccel" in llamadas[0] and "-hwaccel" not in llamadas[1]
    assert fallos  # se recuerda que la GPU falló con ese ffmpeg


def test_compress_keeps_original_when_bigger_or_other_duration(tmp_path, monkeypatch):
    comp = LibraryCompressor(_mgr(tmp_path))
    src = tmp_path / NAME
    src.write_bytes(b"x" * 1000)

    async def bigger_exec(*args, **kwargs):
        Path(args[-1]).write_bytes(b"y" * 2000)
        return FakeProc()

    monkeypatch.setattr(compress_mod.asyncio, "create_subprocess_exec", bigger_exec)

    async def same_duration(self, path):
        return 10.0

    monkeypatch.setattr(LibraryCompressor, "_duration", same_duration)
    assert asyncio.run(comp._compress(src, "hevc_nvenc", [], "p4", 23)) == 0
    assert src.read_bytes() == b"x" * 1000

    async def small_exec(*args, **kwargs):
        Path(args[-1]).write_bytes(b"y" * 400)
        return FakeProc()

    monkeypatch.setattr(compress_mod.asyncio, "create_subprocess_exec", small_exec)
    durations = {str(src): 100.0}

    async def other_duration(self, path):
        return durations.get(str(path), 10.0)

    monkeypatch.setattr(LibraryCompressor, "_duration", other_duration)
    assert asyncio.run(comp._compress(src, "hevc_nvenc", [], "p4", 23)) == 0
    assert src.read_bytes() == b"x" * 1000  # la duración no cuadra: se queda el original


def test_compress_never_replaces_with_an_empty_output(tmp_path, monkeypatch):
    comp = LibraryCompressor(_mgr(tmp_path))
    src = tmp_path / NAME
    src.write_bytes(b"x" * 1000)

    async def empty_exec(*args, **kwargs):
        Path(args[-1]).write_bytes(b"")
        return FakeProc()

    monkeypatch.setattr(compress_mod.asyncio, "create_subprocess_exec", empty_exec)
    assert asyncio.run(comp._compress(src, "hevc_nvenc", [], "p4", 23)) == 0
    assert src.read_bytes() == b"x" * 1000


def test_compress_prueba_el_siguiente_codificador_si_el_primero_falla(tmp_path, monkeypatch):
    comp = LibraryCompressor(_mgr(tmp_path))
    src = tmp_path / NAME
    src.write_bytes(b"x" * 1000)
    llamadas = []

    async def fake_exec(*args, **kwargs):
        llamadas.append(list(args))
        if "h264_qsv" in args:
            Path(args[-1]).write_bytes(b"")
            return FakeProc(1)
        Path(args[-1]).write_bytes(b"y" * 400)
        return FakeProc(0)

    async def same_duration(self, path):
        return 10.0

    monkeypatch.setattr(compress_mod.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(LibraryCompressor, "_duration", same_duration)
    monkeypatch.setattr(compress_mod.encoders, "fallbacks",
                        lambda ffmpeg, encoder: [("libx264", [])])
    monkeypatch.setattr(compress_mod.hwaccel, "decode_args", lambda *a, **k: [])

    saved = asyncio.run(comp._compress(src, "h264_qsv", [], "p4", 23))
    assert saved == 600
    assert len(llamadas) == 2
    assert "h264_qsv" in llamadas[0]
    assert "libx264" in llamadas[1]
    assert "-crf" in llamadas[1]


def test_start_refuses_when_nothing_to_do(tmp_path):
    comp = LibraryCompressor(_mgr(tmp_path))
    res = asyncio.run(comp.start(min_mb=1))
    assert not res["ok"]
    assert comp.status()["running"] is False
