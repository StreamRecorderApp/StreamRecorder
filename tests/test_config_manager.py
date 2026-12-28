import os
import re

from core.config_manager import ConfigManager, ffmpeg_proxy_args, foreign_path, proxy_url


def test_foreign_path_on_this_system():
    assert foreign_path("") is False
    if os.name == "nt":
        assert foreign_path("/home/me/videos")
        assert not foreign_path("C:\\Users\\me\\Videos")
    else:
        assert foreign_path("C:\\Users\\me\\Videos")
        assert foreign_path("\\\\server\\share")
        assert not foreign_path("/home/me/videos")


def test_missing_keys_get_defaults_and_are_kept(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("settings:\n  render_mode: nvenc\n  max_concurrent_renders: 4\n", encoding="utf-8")
    cm = ConfigManager(path)
    assert cm.data["settings"]["render_mode"] == "nvenc"
    assert cm.data["settings"]["max_concurrent_renders"] == 4
    assert cm.data["settings"]["check_interval_seconds"] == 30
    assert cm.data["paths"]["temp_dir"]
    assert cm.data["paths"]["output_dir"]


def test_empty_temp_path_is_resolved(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("paths:\n  temp_dir: ''\n  output_dir: ''\n", encoding="utf-8")
    cm = ConfigManager(path)
    assert cm.data["paths"]["temp_dir"]
    assert cm.data["paths"]["output_dir"]


def test_format_session_name(tmp_path):
    cm = ConfigManager(tmp_path / "config.yaml")
    name = cm.format_session_name("_User", "Chaturbate")
    assert name.startswith("User-Chaturbate-")
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}_\d{2}_\d{2}", name.split("Chaturbate-", 1)[1])


def test_filename_template_default_and_format(tmp_path):
    from datetime import datetime, timedelta, timezone
    from core import filenames
    cm = ConfigManager(tmp_path / "config.yaml")
    assert cm.data["settings"]["filename_template"] == filenames.DEFAULT_FILENAME_TEMPLATE
    dt = datetime(2026, 12, 16, 16, 11, 3, tzinfo=timezone(timedelta(hours=1)))
    assert cm.format_filename("Modelo", "Stripchat", dt) == \
        "Modelo-Stripchat-2026-12-16T16_11_03+01_00.mp4"
    assert cm.format_filename("Modelo", "Stripchat", dt, template="{Platform}_{Date}") == \
        "STRIPCHAT_2026-12-16.mp4"


def test_proxy_helpers():
    assert proxy_url({}) == ""
    assert proxy_url({"proxy_url": " http://p:8080 "}) == "http://p:8080"
    assert ffmpeg_proxy_args({}) == []
    assert ffmpeg_proxy_args({"proxy_url": "http://p:8080"}) == ["-http_proxy", "http://p:8080"]

def test_baja_la_prioridad_del_proceso():
    import os
    from core.system_utils import lower_process_priority
    applied = lower_process_priority()
    assert applied is not None
    if os.name != 'nt':
        assert os.nice(0) >= 10


def test_reload_if_changed_evita_releer_yaml_en_cada_vuelta(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text("settings:\n  check_interval_seconds: 30\n", encoding="utf-8")
    cm = ConfigManager(path)
    calls = []
    original = cm.reload

    def wrapped():
        calls.append(1)
        return original()

    monkeypatch.setattr(cm, "reload", wrapped)
    for _ in range(3):
        cm.reload_if_changed(60.0)
    assert calls == []

    path.write_text("settings:\n  check_interval_seconds: 120\n  # cambio\n", encoding="utf-8")
    cm._last_check -= 120.0
    cm.reload_if_changed(60.0)
    assert len(calls) == 1
    assert cm.data["settings"]["check_interval_seconds"] == 120

    cm._last_check -= 120.0
    cm.reload_if_changed(60.0)
    assert len(calls) == 1
