import pytest

from main import parse_stream_url
from record_url import parse_stream_url as parse_record_stream_url
from web_panel import _fallback_parse_stream_url


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("https://chaturbate.com/user/", ("Chaturbate", "user")),
        ("https://www.chaturbate.com/user/", ("Chaturbate", "user")),
        ("chaturbate.com/user", ("Chaturbate", "user")),
        ("https://stripchat.com/user", ("Stripchat", "user")),
        ("https://stripchat.com/es/user", ("Stripchat", "user")),
        ("https://www.amateur.tv/user", ("AmateurTV", "user")),
        ("https://www.amateur.tv/es/user", ("AmateurTV", "user")),
        ("https://www.camsoda.com/user", ("CamSoda", "user")),
        ("https://example.com/foo", ("Example", "foo")),
    ],
)
def test_parse_stream_url(raw, expected):
    assert parse_stream_url(raw) == expected


def test_parse_stream_url_rejects_empty_and_comments():
    assert parse_stream_url("") is None
    assert parse_stream_url("# comentario") is None
    assert parse_stream_url("https://chaturbate.com/") is None


CAMSODA_LOCALE_CASES = [
    ("https://www.camsoda.com/es/user", ("CamSoda", "user")),
    ("https://www.camsoda.com/en/user", ("CamSoda", "user")),
    ("https://www.camsoda.com/pt/user", ("CamSoda", "user")),
    ("https://www.camsoda.com/user", ("CamSoda", "user")),
    ("https://es.camsoda.com/user", ("CamSoda", "user")),
    ("https://www.camsoda.com/es", ("CamSoda", "es")),
]


@pytest.mark.parametrize("raw, expected", CAMSODA_LOCALE_CASES)
def test_main_parse_stream_url_camsoda_locale_prefix(raw, expected):
    assert parse_stream_url(raw) == expected


@pytest.mark.parametrize("raw, expected", CAMSODA_LOCALE_CASES)
def test_record_url_parse_stream_url_camsoda_locale_prefix(raw, expected):
    assert parse_record_stream_url(raw) == expected


@pytest.mark.parametrize("raw, expected", CAMSODA_LOCALE_CASES)
def test_web_panel_fallback_parse_stream_url_camsoda_locale_prefix(raw, expected):
    assert _fallback_parse_stream_url(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("https://www.amateur.tv/user", ("AmateurTV", "user")),
        ("https://www.amateur.tv/es/user", ("AmateurTV", "user")),
        ("https://www.amateur.tv/en/user", ("AmateurTV", "user")),
        ("https://es.amateur.tv/user", ("AmateurTV", "user")),
    ],
)
def test_web_panel_fallback_parse_stream_url_amateur_locale_prefix(raw, expected):
    assert _fallback_parse_stream_url(raw) == expected


@pytest.mark.parametrize(
    "parser",
    [parse_stream_url, parse_record_stream_url, _fallback_parse_stream_url],
)
def test_web_panel_and_record_parse_stream_url_keep_stripchat_locale(parser):
    assert parser("https://www.stripchat.com/es/user") == ("Stripchat", "user")
