import pytest

from main import parse_stream_url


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
