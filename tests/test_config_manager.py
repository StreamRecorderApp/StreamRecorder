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
