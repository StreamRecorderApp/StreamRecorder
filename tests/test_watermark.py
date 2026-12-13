from pathlib import Path

from core.nvenc_worker import NvencWorker


def _worker(tmp_path: Path, **settings) -> NvencWorker:
    config = {
        "paths": {
            "ffmpeg_path": "ffmpeg",
            "output_dir": str(tmp_path / "out"),
            "temp_dir": str(tmp_path / "tmp"),
        },
        "settings": {**settings},
    }
    return NvencWorker(config)


def test_watermark_defaults_to_empty(tmp_path):
    assert _worker(tmp_path).watermark_text == ""


def test_watermark_text_is_stripped(tmp_path):
    assert _worker(tmp_path, watermark_text="  StreamRecorder  ").watermark_text == "StreamRecorder"


def test_drawtext_filter_has_position_and_size(tmp_path):
    worker = _worker(tmp_path)
    filt = worker._drawtext_filter(tmp_path / "wm.txt", 1920, 1080)
    assert filt.startswith("drawtext=")
    assert "textfile=" in filt
    assert "expansion=none" in filt
    assert "fontsize=36" in filt  # alto / 30
    assert "x=w-tw-18" in filt    # margen = alto / 60
    assert "y=h-th-18" in filt
    assert "fontcolor=white@0.62" in filt
    assert "shadowcolor=black@0.65" in filt


def test_drawtext_filter_uses_a_smaller_margin_on_small_videos(tmp_path):
    worker = _worker(tmp_path)
    filt = worker._drawtext_filter(tmp_path / "wm.txt", 640, 360)
    assert "fontsize=16" in filt  # mínimo 16 aunque 360 / 30 = 12
    assert "x=w-tw-12" in filt    # mínimo 12


def test_filter_path_escapes_slashes_and_colon():
    assert NvencWorker._filter_path(Path(r"C:\Temp\wm.txt")) == "C\\:/Temp/wm.txt"


def test_watermark_font_is_a_real_file_or_none():
    font = NvencWorker._watermark_font()
    assert font is None or Path(font).is_file()
