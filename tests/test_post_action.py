from pathlib import Path

from core import post_action


def test_build_command_fills_placeholders(tmp_path):
    path = tmp_path / "Modelo-Chaturbate-2026-12-14T12_00_00+01_00.mp4"
    cmd = post_action.build_command(
        "mover '{path}' desde {dir} ({name}) de {model} en {platform}",
        path, path.stem)
    assert str(path) in cmd
    assert str(tmp_path) in cmd
    assert "Modelo" in cmd and "Chaturbate" in cmd


def test_build_command_empty():
    assert post_action.build_command("", Path("x.mp4"), "x") is None
    assert post_action.build_command("   ", Path("x.mp4"), "x") is None


def test_build_command_accepts_metadata_for_custom_names(tmp_path):
    path = tmp_path / "STRIPCHAT_[Modelo]_[2026-12-14T12_00_00+01_00].mp4"
    cmd = post_action.build_command("{model}|{platform}|{name}", path, path.stem,
                                    model="Modelo", platform="Stripchat")
    assert cmd == f"Modelo|Stripchat|{path.stem}"


def test_run_launches_process(tmp_path, monkeypatch):
    video = tmp_path / "Modelo-Chaturbate-2026-12-14T12_00_00+01_00.mp4"
    video.write_bytes(b"x")
    calls = []

    class FakeProc:
        pass

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return FakeProc()

    monkeypatch.setattr(post_action.subprocess, "Popen", fake_popen)
    proc = post_action.run("echo {path}", video, video.stem, tmp_path / "logs")
    assert isinstance(proc, FakeProc)
    assert str(video) in calls[0][0][-1]
    assert (tmp_path / "logs" / "post_action.log").exists()


def test_run_skips_missing_file_or_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(post_action.subprocess, "Popen",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe lanzarse")))
    assert post_action.run("", tmp_path / "x.mp4", "x", tmp_path) is None
    assert post_action.run("echo hola", tmp_path / "no-existe.mp4", "x", tmp_path) is None
