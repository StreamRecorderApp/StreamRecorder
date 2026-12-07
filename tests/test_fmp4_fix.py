import struct

from core.fmp4_fix import _boxes, _unescape


def _box(typ: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), typ) + payload


def test_boxes_walks_top_level():
    data = _box(b"ftyp", b"iso6") + _box(b"moov")
    assert [(typ, end - start) for typ, start, end in _boxes(data, 0, len(data))] == [
        (b"ftyp", 4),
        (b"moov", 0),
    ]


def test_boxes_ignores_truncated_data():
    truncated = struct.pack(">I4s", 100, b"moof") + b"x"
    assert list(_boxes(truncated, 0, len(truncated))) == []


def test_boxes_handles_large_size():
    payload = b"hola"
    data = struct.pack(">I4sQ", 1, b"mdat", 16 + len(payload)) + payload
    assert list(_boxes(data, 0, len(data))) == [(b"mdat", 16, 20)]


def test_unescape_removes_emulation_bytes():
    assert _unescape(b"\x00\x00\x03\x00\x00\x03\x01") == b"\x00\x00\x00\x00\x01"
    assert _unescape(b"\x00\x00\x03\x03") == b"\x00\x00\x03"
