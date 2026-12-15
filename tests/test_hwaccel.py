"""Detección y uso de la decodificación por GPU (core/hwaccel.py)."""
import pytest

from core import hwaccel


@pytest.fixture(autouse=True)
def _limpia():
    hwaccel.reset()
    yield
    hwaccel.reset()


def _fake_hwaccels(monkeypatch, methods, platform="win32"):
    class Res:
        stdout = "Hardware acceleration methods:\n" + "\n".join(methods) + "\n"

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return Res()

    monkeypatch.setattr(hwaccel.subprocess, "run", fake_run)
    monkeypatch.setattr(hwaccel.sys, "platform", platform)
    return calls


def test_detecta_cuda(monkeypatch):
    _fake_hwaccels(monkeypatch, ["cuda", "d3d11va"])
    assert hwaccel.method("ffmpeg") == "cuda"


def test_consulta_los_metodos_una_sola_vez(monkeypatch):
    calls = _fake_hwaccels(monkeypatch, ["cuda"])
    hwaccel.method("ffmpeg")
    hwaccel.method("ffmpeg")
    hwaccel.decode_args("ffmpeg")
    assert len(calls) == 1


def test_sin_gpu_no_hay_argumentos(monkeypatch):
    _fake_hwaccels(monkeypatch, [])
    assert hwaccel.method("ffmpeg") is None
    assert hwaccel.decode_args("ffmpeg") == []


def test_apagado_desde_los_ajustes(monkeypatch):
    _fake_hwaccels(monkeypatch, ["cuda"])
    assert hwaccel.decode_args("ffmpeg", "off", encoder="h264_nvenc") == []
    assert hwaccel.decode_args("ffmpeg", "cpu") == []


def test_fotogramas_en_la_gpu_solo_si_el_codificador_es_compatible(monkeypatch):
    _fake_hwaccels(monkeypatch, ["cuda"])
    assert hwaccel.decode_args("ffmpeg", "auto", encoder="h264_nvenc") == [
        "-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    # con marca de agua el filtro va en el procesador: los fotogramas vuelven a memoria normal
    assert hwaccel.decode_args("ffmpeg", "auto", encoder="h264_nvenc", has_filters=True) == [
        "-hwaccel", "cuda"]
    # libx264 no acepta fotogramas de la GPU
    assert hwaccel.decode_args("ffmpeg", "auto", encoder="libx264") == ["-hwaccel", "cuda"]


def test_macos_prefiere_videotoolbox(monkeypatch):
    _fake_hwaccels(monkeypatch, ["cuda", "videotoolbox"], platform="darwin")
    assert hwaccel.method("ffmpeg") == "videotoolbox"


def test_un_fallo_de_la_gpu_se_recuerda(monkeypatch):
    _fake_hwaccels(monkeypatch, ["cuda"])
    assert hwaccel.method("ffmpeg") == "cuda"
    hwaccel.disable("ffmpeg")
    assert hwaccel.decode_args("ffmpeg", "auto", encoder="h264_nvenc") == []


def test_describe_para_el_panel(monkeypatch):
    _fake_hwaccels(monkeypatch, ["cuda"])
    monkeypatch.setattr(hwaccel, "_gpu_name", lambda: "NVIDIA GeForce RTX 4080 SUPER")
    assert hwaccel.describe("ffmpeg") == {
        "method": "cuda",
        "name": "NVIDIA GeForce RTX 4080 SUPER",
        "available": ["cuda"],
    }
