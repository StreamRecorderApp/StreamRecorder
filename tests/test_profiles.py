from core.profiles import _extras, _image_mime_bytes, _key, _links, _plain


def test_plain_html_to_text():
    assert _plain("<p>Hola <b>mundo</b></p>") == "Hola mundo"
    assert _plain("linea1<br>linea2") == "linea1\nlinea2"
    assert _plain("&amp; &lt;fin&gt;") == "& <fin>"
    assert _plain(None) == ""


def test_plain_limits_length():
    assert len(_plain("x" * 500, limit=10)) == 10


def test_image_mime_by_signature():
    assert _image_mime_bytes(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert _image_mime_bytes(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert _image_mime_bytes(b"GIF89a") == "image/gif"
    assert _image_mime_bytes(b"RIFF\x00\x00\x00\x00WEBP") == "image/webp"
    assert _image_mime_bytes(b"no es una imagen") == ""


def test_cache_key_is_lowercase():
    assert _key("Chaturbate", "User.Name") == "chaturbate__user.name"

def test_links_from_bio_text():
    text = '<p>sígueme en https://twitter.com/modelo y en https://www.instagram.com/modelo/.</p>'
    assert _links(text, None) == ["https://twitter.com/modelo", "https://www.instagram.com/modelo/"]
    assert _links("sin enlaces") == []
    # sin repetir y con tope
    many = " ".join(f"https://x.com/{i}" for i in range(20))
    assert len(_links(many)) == 10


def test_extras_skip_empty_values():
    out = _extras(("gender", "Female"), ("hair", None), ("body", "  "))
    assert out == [{"key": "gender", "value": "Female"}]
