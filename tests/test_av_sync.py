"""Sincronía audio/vídeo al muxear los archivos finales (issue #18)."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import encoders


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
        self.stdin = None

    async def wait(self):
        return self.returncode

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


def _option_before(cmd: list[str], option: str, token: str) -> list[str]:
    """Devuelve los argumentos que preceden a `token` (para comprobar el orden de -itsoffset)."""
    idx = cmd.index(token)
    return cmd[:idx]


def test_sync_delays_retrasa_la_pista_que_empieza_mas_tarde():
    from core.nvenc_worker import NvencWorker

    assert NvencWorker._sync_delays(15802.950, 15803.200) == (0.0, pytest.approx(0.250))
    assert NvencWorker._sync_delays(10.0, 9.75) == (pytest.approx(0.25), 0.0)
    assert NvencWorker._sync_delays(10.0, 10.0005) == (0.0, 0.0)
    assert NvencWorker._sync_delays(None, 3.0) == (0.0, 0.0)
    assert NvencWorker._sync_delays(3.0, None) == (0.0, 0.0)


def test_delay_args():
    from core.nvenc_worker import NvencWorker

    assert NvencWorker._delay_args(0.0) == []
    assert NvencWorker._delay_args(0.2500001) == ["-itsoffset", "0.250000"]


def test_stream_start_time_lee_pista_y_recurre_al_formato(tmp_path, monkeypatch):
    from core import nvenc_worker

    media = tmp_path / "merged.mp4"
    media.write_bytes(b"x")
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(stdout=json.dumps({
            "streams": [{"start_time": "15802.950000"}],
            "format": {"start_time": "15802.000000"},
        }))

    monkeypatch.setattr(nvenc_worker.subprocess, "run", fake_run)
    worker = _worker(tmp_path)
    assert worker._stream_start_time(media, "v:0") == pytest.approx(15802.950)
    assert "-select_streams" in calls[0] and "v:0" in calls[0]

    monkeypatch.setattr(nvenc_worker.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"streams": [], "format": {"start_time": "42.5"}})))
    assert worker._stream_start_time(media, "a:0") == pytest.approx(42.5)

    monkeypatch.setattr(nvenc_worker.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"streams": [{"start_time": "N/A"}], "format": {}})))
    assert worker._stream_start_time(media, "v:0") is None

    def boom(*args, **kwargs):
        raise OSError("ffprobe no disponible")

    monkeypatch.setattr(nvenc_worker.subprocess, "run", boom)
    assert worker._stream_start_time(media, "v:0") is None


def test_encode_coloca_itsoffset_antes_de_la_entrada_de_audio(monkeypatch, tmp_path):
    from core import nvenc_worker

    cmds = []

    async def fake_exec(*args, **kwargs):
        cmds.append(list(args))
        Path(args[-1]).write_bytes(b"video")
        return _FakeProc()

    monkeypatch.setattr(nvenc_worker.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(nvenc_worker.hwaccel, "decode_args", lambda *a, **k: [])
    worker = _worker(tmp_path)
    starts = {
        ("v", "v:0"): 15802.950,
        ("a", "a:0"): 15803.200,
    }
    monkeypatch.setattr(
        worker, "_stream_start_time",
        lambda media, selector, key=None: starts[(Path(media).stem[0], selector)],
    )
    video = tmp_path / "v_merged.mp4"
    audio = tmp_path / "a_merged.mp4"
    video.write_bytes(b"x")
    audio.write_bytes(b"y")
    out = tmp_path / "out.mp4"
    ok, _ = asyncio.run(worker._encode_render(
        video, None, audio, True, "libx264", encoders.extra_args("libx264"),
        None, out, lambda done, speed: None,
    ))
    assert ok and len(cmds) == 1
    cmd = cmds[0]
    audio_at = cmd.index(str(audio))
    assert cmd[audio_at - 1] == "-i"
    assert cmd[audio_at - 3:audio_at] == ["-itsoffset", "0.250000", "-i"]
    video_at = cmd.index(str(video))
    assert "-itsoffset" not in cmd[:video_at]


def test_encode_retrasa_video_si_su_inicio_es_posterior(monkeypatch, tmp_path):
    from core import nvenc_worker

    cmds = []

    async def fake_exec(*args, **kwargs):
        cmds.append(list(args))
        Path(args[-1]).write_bytes(b"video")
        return _FakeProc()

    monkeypatch.setattr(nvenc_worker.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(nvenc_worker.hwaccel, "decode_args", lambda *a, **k: [])
    worker = _worker(tmp_path)
    monkeypatch.setattr(
        worker, "_stream_start_time",
        lambda media, selector, key=None: 9.5 if selector == "v:0" else 9.0,
    )
    video = tmp_path / "merged.mp4"
    audio = tmp_path / "audio.mp4"
    video.write_bytes(b"x")
    audio.write_bytes(b"y")
    ok, _ = asyncio.run(worker._encode_render(
        video, None, audio, True, "libx264", encoders.extra_args("libx264"),
        None, tmp_path / "out.mp4", lambda done, speed: None,
    ))
    assert ok
    cmd = cmds[0]
    video_at = cmd.index(str(video))
    assert cmd[video_at - 3:video_at] == ["-itsoffset", "0.500000", "-i"]
    audio_at = cmd.index(str(audio))
    assert cmd[audio_at - 1] == "-i"
    assert "-itsoffset" not in cmd[cmd.index(str(video)) + 1:audio_at]


def _fake_copy_exec(cmds, writes):
    async def fake_exec(*args, **kwargs):
        cmds.append(list(args))
        out = Path(args[-1])
        if "%03d" in out.name:
            for i in writes:
                (out.parent / out.name.replace("%03d", f"{i:03d}")).write_bytes(b"video")
        else:
            out.write_bytes(b"video")
        return _FakeProc()

    return fake_exec


def test_copy_con_pipe_usa_video_start_y_retrasa_el_audio(monkeypatch, tmp_path):
    from core import nvenc_worker

    cmds = []
    monkeypatch.setattr(nvenc_worker.asyncio, "create_subprocess_exec",
                        _fake_copy_exec(cmds, [0]))
    monkeypatch.setattr(nvenc_worker, "shutil", nvenc_worker.shutil)
    worker = _worker(tmp_path)
    monkeypatch.setattr(worker, "_stream_start_time", lambda media, selector, key=None: 15803.200)
    audio = tmp_path / "audio.mp4"
    audio.write_bytes(b"a")
    out = tmp_path / "out" / "final.mp4"
    ok = asyncio.run(worker._copy_render(
        "pipe:0", audio, "Modelo-Chaturbate-final", out, "job1", [(0.0, None, 1280, 720)],
        video_start=15802.950,
    ))
    assert ok and len(cmds) == 1
    cmd = cmds[0]
    audio_at = cmd.index(str(audio))
    assert cmd[audio_at - 3:audio_at] == ["-itsoffset", "0.250000", "-i"]
    pipe_at = cmd.index("pipe:0")
    assert "-itsoffset" not in cmd[:pipe_at]


def test_copy_de_archivo_sondea_ambas_pistas_y_segmenta_con_offset(monkeypatch, tmp_path):
    from core import nvenc_worker

    cmds = []
    monkeypatch.setattr(nvenc_worker.asyncio, "create_subprocess_exec",
                        _fake_copy_exec(cmds, [0, 1]))
    worker = _worker(tmp_path)
    starts = {}

    def fake_start(media, selector, key=None):
        starts[selector] = Path(media).stem
        return 20.25 if selector == "v:0" else 20.0

    monkeypatch.setattr(worker, "_stream_start_time", fake_start)
    video = tmp_path / "merged.mp4"
    audio = tmp_path / "audio.mp4"
    video.write_bytes(b"v")
    audio.write_bytes(b"a")
    out = tmp_path / "out" / "final.mp4"
    runs = [(0.0, 5.0, 1280, 720), (5.0, None, 1920, 1080)]
    ok = asyncio.run(worker._copy_render(
        str(video), audio, "Modelo-Stripchat-final", out, "job2", runs,
    ))
    assert ok and len(cmds) == 1
    assert starts == {"v:0": "merged", "a:0": "audio"}
    cmd = cmds[0]
    video_at = cmd.index(str(video))
    assert cmd[video_at - 3:video_at] == ["-itsoffset", "0.250000", "-i"]
    audio_at = cmd.index(str(audio))
    assert cmd[audio_at - 1] == "-i"
    assert "-itsoffset" not in cmd[video_at:audio_at]
    assert "-f" in cmd and "segment" in cmd and "-reset_timestamps" in cmd
