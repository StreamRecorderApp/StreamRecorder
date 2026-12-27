"""Nombres de archivo configurables (issue #9) e índice de los vídeos finales."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time

from core import filenames, library

SETTINGS = {"timezone_offset_hours": 1, "timezone_label": "+01_00"}
DT = datetime(2026, 12, 16, 16, 11, 3, tzinfo=timezone(timedelta(hours=1)))


def test_default_template_matches_the_classic_name():
    name = filenames.format_filename(None, "Example_Model", "Chaturbate", DT, SETTINGS)
    assert name == "Example_Model-Chaturbate-2026-12-16T16_11_03+01_00.mp4"


def test_custom_template_keeps_literal_characters():
    name = filenames.format_filename(
        "{Platform}_[{model_username}]_[{DateTime}]", "model1294", "Stripchat", DT, SETTINGS)
    assert name == "STRIPCHAT_[model1294]_[2026-12-16T16_11_03+01_00].mp4"


def test_platform_placeholder_case():
    upper = filenames.format_filename("{Platform}", "Modelo", "Chaturbate", DT, SETTINGS)
    same = filenames.format_filename("{platform}", "Modelo", "Chaturbate", DT, SETTINGS)
    assert upper == "CHATURBATE.mp4"
    assert same == "Chaturbate.mp4"


def test_date_and_time_placeholders_and_unknown_tokens():
    name = filenames.format_filename("{Date}_{Time}_{nada}", "Modelo", "Stripchat", DT, SETTINGS)
    assert name == "2026-12-16_16_11_03_{nada}.mp4"


def test_invalid_windows_characters_are_replaced():
    name = filenames.format_filename('a<b>c:d"e/f\\g|h?i*j', "Modelo", "Stripchat", DT, SETTINGS)
    assert name == "a_b_c_d_e_f_g_h_i_j.mp4"


def test_mp4_is_not_duplicated_and_trailing_dots_spaces_removed():
    assert filenames.format_filename("hola.mp4", "Modelo", "Stripchat", DT, SETTINGS) == "hola.mp4"
    assert filenames.format_filename("hola.MP4", "Modelo", "Stripchat", DT, SETTINGS) == "hola.mp4"
    assert filenames.format_filename("hola.  ", "Modelo", "Stripchat", DT, SETTINGS) == "hola.mp4"


def test_empty_template_reserved_names_and_fallback():
    assert filenames.format_filename("", "Modelo", "Stripchat", DT, SETTINGS) == \
        filenames.format_filename(None, "Modelo", "Stripchat", DT, SETTINGS)
    assert filenames.format_filename("CON", "Modelo", "Stripchat", DT, SETTINGS) == "_CON.mp4"
    assert filenames.format_filename("  .  ", "Modelo", "Stripchat", DT, SETTINGS) == "video.mp4"


def test_long_templates_are_capped():
    name = filenames.format_filename("x" * 400, "Modelo", "Stripchat", DT, SETTINGS)
    assert name.endswith(".mp4")
    assert len(name) <= filenames._MAX_STEM + len(".mp4")


def test_username_and_platform_are_cleaned_but_template_text_is_not():
    name = filenames.format_filename("{model_username}-{platform} mi plantilla",
                                     "../../evil", "../Chaturbate", DT, SETTINGS)
    assert name == "evil-Chaturbate mi plantilla.mp4"
    assert "/" not in name and "\\" not in name
    name = filenames.format_filename("{model_username}", "_User", "Chaturbate", DT, SETTINGS)
    assert name == "User.mp4"


def test_preview_and_session_details():
    assert filenames.preview_filename("{model_username}_{Platform}", SETTINGS, start_dt=DT) == \
        "model1294_STRIPCHAT.mp4"
    details = filenames.parse_session_details("Modelo-Chaturbate-2026-12-16T16_11_03+01_00", SETTINGS)
    assert details is not None
    assert details["username"] == "Modelo"
    assert details["platform"] == "Chaturbate"
    assert details["model"] == "chaturbate::modelo"
    assert details["start"] == DT.timestamp()
    assert filenames.parse_session_details("hola.mp4", SETTINGS) is None
    assert filenames.format_filename_for_session(None, "Modelo-Chaturbate-2026-12-16T16_11_03+01_00",
                                                 SETTINGS) == \
        "Modelo-Chaturbate-2026-12-16T16_11_03+01_00.mp4"


def test_parse_session_details_honours_embedded_offset():
    details = filenames.parse_session_details("Modelo-Chaturbate-2026-12-16T16_11_03+05_00", None)
    assert details is not None
    assert details["start"] == datetime(2026, 12, 16, 16, 11, 3,
                                        tzinfo=timezone(timedelta(hours=5))).timestamp()


def test_index_register_lookup_find_and_remove(tmp_path):
    out = tmp_path / "out"
    folder = out / "Modelo"
    folder.mkdir(parents=True)
    f = folder / "STRIPCHAT_[Modelo]_[2026-12-16T16_11_03+01_00].mp4"
    f.write_bytes(b"x")

    assert filenames.lookup_output(out, f) is None
    filenames.register_output(out, f, model="stripchat::modelo", start=DT.timestamp(),
                              username="Modelo", platform="Stripchat")
    entry = filenames.lookup_output(out, f)
    assert entry is not None
    assert entry["model"] == "stripchat::modelo"
    assert entry["username"] == "Modelo"
    assert entry["platform"] == "Stripchat"

    session = "Modelo-Stripchat-2026-12-16T16_11_03+01_00"
    f2 = folder / "otro nombre.mp4"
    f2.write_bytes(b"y")
    assert filenames.register_output_for_session(out, f2, session, SETTINGS) is not None
    assert filenames.find_session_output(out, session) == f2

    filenames.remove_output(out, f2)
    assert filenames.lookup_output(out, f2) is None
    filenames.remove_outputs(out, [f])
    assert filenames.lookup_output(out, f) is None


def test_library_lists_custom_names_only_when_indexed(tmp_path):
    out = tmp_path / "out"
    folder = out / "Modelo"
    folder.mkdir(parents=True)
    custom = folder / "Mi nombre raro [1].mp4"
    custom.write_bytes(b"x")
    other = out / "otro.mp4"
    other.write_bytes(b"x")

    assert library.list_videos(out) == []
    filenames.register_output(out, custom, model="stripchat::modelo", start=DT.timestamp(),
                              username="Modelo", platform="Stripchat")
    videos = library.list_videos(out)
    assert [v.path for v in videos] == [custom]
    assert videos[0].model == "stripchat::modelo"
    assert videos[0].username == "Modelo"
    assert library.resolve_library_path(out, "Modelo/Mi nombre raro [1].mp4") == custom
    assert library.resolve_library_path(out, "otro.mp4") is None


def test_cleanup_uses_index_metadata(tmp_path, data_dir):
    out = tmp_path / "out"
    tmp = tmp_path / "tmp"
    out.mkdir()
    f = out / "personalizado.mp4"
    f.write_bytes(b"x" * 10)
    old_start = time.time() - 10 * 86400
    filenames.register_output(out, f, model="stripchat::modelo", start=old_start,
                              username="Modelo", platform="Stripchat")

    plan = library.cleanup_plan(out, tmp, max_age_days=5, max_gb_per_model=0)
    assert [v.path for v, _reason in plan] == [f]
    deleted, freed = library.apply_cleanup(plan, out, tmp)
    assert (deleted, freed) == (1, 10)
    assert not f.exists()
    assert filenames.lookup_output(out, f) is None
