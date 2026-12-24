"""Codificadores GPU y vuelta a CPU (core/encoders.py)."""
import asyncio
from pathlib import Path

import pytest

from core import encoders


@pytest.fixture(autouse=True)
def _limpia():
    encoders.reset()
    yield
    encoders.reset()


def test_familias_y_etiquetas():
    assert encoders.family("hevc_nvenc") == "nvenc"
    assert encoders.family("av1_amf") == "amf"
    assert encoders.family("h264_qsv") == "qsv"
    assert encoders.family("hevc_vaapi") == "vaapi"
    assert encoders.family("h264_videotoolbox") == "videotoolbox"
    assert encoders.family("libx264") == "cpu"
    assert encoders.label("h264_amf") == "AMF"
    assert encoders.label("hevc_vaapi") == "VA-API"


def test_argumentos_de_calidad_por_familia():
    assert encoders.encode_arg_variants("h264_nvenc", "p4", 23)[0] == [
        "-preset", "p4", "-rc", "vbr", "-cq", "23"]
    assert encoders.encode_arg_variants("hevc_nvenc", "p7", 20)[0] == [
        "-preset", "p7", "-rc", "vbr", "-cq", "20"]
    assert encoders.encode_arg_variants("h264_amf", "p4", 23)[0] == [
        "-quality", "balanced", "-rc", "cqp", "-qp_i", "23", "-qp_p", "23"]
    assert encoders.encode_arg_variants("h264_qsv", "p3", 23)[0] == [
        "-preset", "fast", "-global_quality", "23"]
    assert encoders.encode_arg_variants("hevc_vaapi", "p4", 23)[0] == [
        "-rc_mode", "CQP", "-qp", "23"]
    assert encoders.encode_arg_variants("libx264", "p4", 23) == [
        ["-preset", "veryfast", "-crf", "23"]]


def test_videotoolbox_usa_calidad_en_apple_silicon_y_bitrate_en_intel(monkeypatch):
    monkeypatch.setattr(encoders, "_apple_silicon", lambda: True)
    variants = encoders.encode_arg_variants("h264_videotoolbox", "p4", 23)
    assert variants[0] == ["-q:v", "77"]
    assert variants[-1] == ["-b:v", "6M"]

    monkeypatch.setattr(encoders, "_apple_silicon", lambda: False)
    assert encoders.encode_arg_variants("h264_videotoolbox", "p4", 23) == [["-b:v", "6M"]]


def test_vaapi_anade_dispositivo_y_sube_los_fotogramas(monkeypatch):
    monkeypatch.setattr(encoders.hwaccel, "vaapi_device", lambda: "/dev/dri/renderD129")
    assert encoders.input_args("h264_vaapi", []) == [
        "-vaapi_device", "/dev/dri/renderD129"]
    assert encoders.input_args("h264_vaapi", ["-vaapi_device", "/dev/dri/renderD128"]) == [
        "-vaapi_device", "/dev/dri/renderD128"]
    assert encoders.input_args("h264_nvenc", []) == []

    # Sin fotogramas VAAPI de la decodificación hay que subirlos con hwupload.
    assert encoders.video_filter("h264_vaapi") == "format=nv12,hwupload"
    assert encoders.video_filter("h264_vaapi", "drawtext=text=x") == (
        "drawtext=text=x,format=nv12,hwupload")
    # Si la decodificación ya deja fotogramas en VAAPI no hace falta el filtro.
    assert encoders.video_filter(
        "h264_vaapi", None, ["-hwaccel", "vaapi", "-hwaccel_output_format", "vaapi"]) is None
    assert encoders.video_filter("h264_nvenc", "drawtext=text=x") == "drawtext=text=x"


def test_candidatos_saltan_a_amd_si_nvenc_no_funciona(monkeypatch):
    monkeypatch.setattr(encoders.sys, "platform", "win32")
    monkeypatch.setattr(encoders, "available_encoders", lambda ffmpeg: frozenset({
        "h264_nvenc", "h264_amf", "h264_qsv", "libx264",
    }))
    probed = []

    def fake_probe(ffmpeg, encoder):
        probed.append(encoder)
        return encoder == "h264_amf"

    monkeypatch.setattr(encoders, "_probe", fake_probe)
    result = encoders.candidates("ffmpeg", "h264")
    # Se prueba NVIDIA (falla) y AMD (funciona); Quick Sync queda como reserva sin probar.
    assert probed == ["h264_nvenc", "h264_amf"]
    assert [name for name, _ in result] == ["h264_amf", "h264_qsv", "libx264"]
    assert result[0][1] == []
    assert encoders.fallbacks("ffmpeg", "h264_amf") == [
        ("h264_qsv", []), ("libx264", [])]


def test_candidatos_no_prueban_el_resto_si_el_primero_funciona(monkeypatch):
    monkeypatch.setattr(encoders.sys, "platform", "win32")
    monkeypatch.setattr(encoders, "available_encoders", lambda ffmpeg: frozenset({
        "h264_nvenc", "h264_amf", "h264_qsv", "libx264",
    }))
    probed = []

    def fake_probe(ffmpeg, encoder):
        probed.append(encoder)
        return encoder == "h264_nvenc"

    monkeypatch.setattr(encoders, "_probe", fake_probe)
    result = encoders.candidates("ffmpeg", "h264")
    # Solo se prueba el primero; los demás quedan como reserva sin probar.
    assert probed == ["h264_nvenc"]
    assert [name for name, _ in result] == [
        "h264_nvenc", "h264_amf", "h264_qsv", "libx264"]


def test_candidatos_sin_gpu_usan_cpu(monkeypatch):
    monkeypatch.setattr(encoders.sys, "platform", "win32")
    monkeypatch.setattr(encoders, "available_encoders", lambda ffmpeg: frozenset({
        "hevc_nvenc", "hevc_amf", "libx265", "libx264",
    }))
    monkeypatch.setattr(encoders, "_probe", lambda ffmpeg, encoder: False)
    result = encoders.candidates("ffmpeg", "hevc")
    assert [name for name, _ in result] == ["libx265", "libx264"]
    assert result[0][1] == ["-tag:v", "hvc1"]  # HEVC con hvc1 también en CPU
    assert result[1][1] == []


def test_candidatos_vaapi_en_linux(monkeypatch):
    monkeypatch.setattr(encoders.sys, "platform", "linux")
    monkeypatch.setattr(encoders.hwaccel, "vaapi_device", lambda: "/dev/dri/renderD128")
    monkeypatch.setattr(encoders, "available_encoders", lambda ffmpeg: frozenset({
        "h264_nvenc", "h264_vaapi", "libx264",
    }))
    monkeypatch.setattr(encoders, "_probe", lambda ffmpeg, encoder: encoder == "h264_vaapi")
    result = encoders.candidates("ffmpeg", "h264")
    assert [name for name, _ in result] == ["h264_vaapi", "libx264"]


def test_orden_preferido_por_plataforma(monkeypatch):
    monkeypatch.setattr(encoders.sys, "platform", "win32")
    assert encoders.families() == ["nvenc", "amf", "qsv"]
    monkeypatch.setattr(encoders.sys, "platform", "darwin")
    assert encoders.families() == ["videotoolbox"]
    monkeypatch.setattr(encoders.sys, "platform", "linux")
    assert encoders.families()[0] == "nvenc"
    assert "vaapi" in encoders.families()


def test_available_encoders_consulta_ffmpeg_una_vez(monkeypatch):
    calls = []

    class Res:
        stdout = " V....D h264_nvenc NVIDIA\n V..... h264_qsv Intel\n A....D aac AAC\n"

        returncode = 0

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return Res()

    monkeypatch.setattr(encoders.subprocess, "run", fake_run)
    first = encoders.available_encoders("ffmpeg")
    second = encoders.available_encoders("ffmpeg")
    assert first == {"h264_nvenc", "h264_qsv", "aac"}
    assert second is first
    assert len(calls) == 1


class _FakeStdout:
    async def readline(self):
        return b""


class _FakeStderr:
    async def read(self):
        return b""


class _FakeProc:
    def __init__(self):
        self.returncode = 0
        self.stdout = _FakeStdout()
        self.stderr = _FakeStderr()

    async def wait(self):
        return 0

    def kill(self):
        pass


def _worker(tmp_path: Path):
    from core.nvenc_worker import NvencWorker
    return NvencWorker({
        "paths": {
            "output_dir": str(tmp_path / "out"),
            "temp_dir": str(tmp_path / "tmp"),
            "ffmpeg_path": "ffmpeg",
        },
        "settings": {"nvenc_preset": "p4", "nvenc_cq": 23},
    })


def _capture_render_command(monkeypatch, tmp_path: Path, encoder: str, vf=None, hw=None):
    from core import nvenc_worker

    cmds = []

    async def fake_exec(*args, **kwargs):
        cmds.append(list(args))
        Path(args[-1]).write_bytes(b"video")
        return _FakeProc()

    monkeypatch.setattr(nvenc_worker.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(nvenc_worker.hwaccel, "decode_args", lambda *a, **k: list(hw or []))
    monkeypatch.setattr(nvenc_worker.encoders.hwaccel, "vaapi_device",
                        lambda: "/dev/dri/renderD128")
    worker = _worker(tmp_path)
    video = tmp_path / "merged.mp4"
    video.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    ok, _ = asyncio.run(worker._encode_render(
        video, None, None, False, encoder, encoders.extra_args(encoder),
        vf, out, lambda done, speed: None,
    ))
    assert ok and cmds
    return cmds[-1]


def test_render_con_amf_usa_sus_argumentos(monkeypatch, tmp_path):
    cmd = _capture_render_command(monkeypatch, tmp_path, "h264_amf")
    codec_at = cmd.index("-c:v")
    assert cmd[codec_at:codec_at + 8] == [
        "-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp", "-qp_i", "23",
    ]
    assert "-cq" not in cmd


def test_render_con_vaapi_anade_dispositivo_y_hwupload(monkeypatch, tmp_path):
    cmd = _capture_render_command(monkeypatch, tmp_path, "hevc_vaapi")
    assert cmd[cmd.index("-vaapi_device") + 1] == "/dev/dri/renderD128"
    assert cmd[cmd.index("-vf") + 1] == "format=nv12,hwupload"
    assert cmd[cmd.index("-rc_mode") + 1] == "CQP"
    assert "-qp" in cmd and "-tag:v" in cmd and "hvc1" in cmd


def test_render_vaapi_con_marca_de_agua_sube_los_fotogramas(monkeypatch, tmp_path):
    filt = "drawtext=textfile='wm.txt'"
    cmd = _capture_render_command(monkeypatch, tmp_path, "h264_vaapi", vf=filt)
    assert cmd[cmd.index("-vf") + 1] == f"{filt},format=nv12,hwupload"


def test_render_reintenta_otra_variante_del_mismo_codificador(monkeypatch, tmp_path):
    from core import nvenc_worker

    cmds = []

    async def fake_exec(*args, **kwargs):
        cmds.append(list(args))
        proc = _FakeProc()
        if "-quality" in args:
            proc.returncode = 1
            Path(args[-1]).write_bytes(b"")
        else:
            Path(args[-1]).write_bytes(b"video")
        return proc

    monkeypatch.setattr(nvenc_worker.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(nvenc_worker.hwaccel, "decode_args", lambda *a, **k: [])
    worker = _worker(tmp_path)
    video = tmp_path / "merged.mp4"
    video.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    ok, _ = asyncio.run(worker._encode_render(
        video, None, None, False, "h264_amf", [], None, out, lambda done, speed: None,
    ))
    assert ok and len(cmds) == 2
    assert "-quality" in cmds[0]
    assert "-quality" not in cmds[1]
    assert "-rc" in cmds[1] and "-qp_i" in cmds[1]


def test_render_en_cpu_usa_libx264_con_crf(monkeypatch, tmp_path):
    cmd = _capture_render_command(monkeypatch, tmp_path, "libx264")
    at = cmd.index("-c:v")
    assert cmd[at:at + 5] == ["-c:v", "libx264", "-preset", "veryfast", "-crf"]
    assert cmd[cmd.index("-crf") + 1] == "23"
