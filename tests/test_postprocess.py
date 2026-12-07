from core.postprocess import SESSION_RE, clean_model_key, parse_session_name


def test_parse_session_name():
    parsed = parse_session_name("Example_Model-Chaturbate-2026-12-07T21_14_08+01_00.mp4")
    assert parsed is not None
    key, start = parsed
    assert key == "chaturbate::example_model"
    assert start > 0


def test_parse_session_name_with_hyphen_in_user():
    parsed = parse_session_name("my-model-Stripchat-2026-12-07T21_14_08+01_00")
    assert parsed is not None
    assert parsed[0] == "stripchat::my-model"


def test_parse_session_name_rejects_other_files():
    assert parse_session_name("hola.mp4") is None
    assert parse_session_name("Modelo-Chaturbate-sin-fecha.mp4") is None
    assert not SESSION_RE.match("Modelo-Chaturbate-sin-fecha")


def test_clean_model_key():
    assert clean_model_key("Chaturbate::_user") == "Chaturbate::user"
    assert clean_model_key("chaturbate::user") == "chaturbate::user"
