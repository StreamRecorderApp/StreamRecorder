"""Caché de segmentos del visor en directo: evita volver a pedir al CDN segmentos ya precargados."""
from api import LiveSegmentCache


def test_guarda_y_devuelve_segmentos():
    cache = LiveSegmentCache(max_entries=4, max_bytes=1024)
    cache.put("a", b"12345", "video/mp4")
    item = cache.get("a")
    assert item == {"data": b"12345", "ctype": "video/mp4"}
    assert len(cache) == 1
    assert cache.nbytes == 5
    assert cache.get("no-existe") is None


def test_ignora_vacios_y_demasiado_grandes():
    cache = LiveSegmentCache(max_entries=4, max_bytes=10)
    cache.put("vacio", b"")
    cache.put("grande", b"12345678901")
    assert len(cache) == 0
    assert cache.nbytes == 0


def test_evita_por_numero_de_entradas():
    cache = LiveSegmentCache(max_entries=2, max_bytes=1024)
    cache.put("a", b"1")
    cache.put("b", b"2")
    cache.get("a")  # reciente: se conserva al añadir la siguiente
    cache.put("c", b"3")
    assert cache.get("a") is not None
    assert cache.get("c") is not None
    assert cache.get("b") is None
    assert len(cache) == 2


def test_evita_por_tamano():
    cache = LiveSegmentCache(max_entries=10, max_bytes=12)
    cache.put("a", b"123456")
    cache.put("b", b"123456")
    assert cache.get("a") is not None
    assert cache.get("b") is not None
    cache.put("c", b"123456")
    assert cache.get("a") is None
    assert cache.get("b") is not None and cache.get("c") is not None
    assert cache.nbytes <= 12


def test_reemplazar_la_misma_url_no_duplica_tamano():
    cache = LiveSegmentCache(max_entries=10, max_bytes=100)
    cache.put("a", b"1234")
    cache.put("a", b"123456")
    assert len(cache) == 1
    assert cache.nbytes == 6
    assert cache.get("a")["data"] == b"123456"


def test_clave_canonica_de_segmento_ignora_el_token():
    import api

    k1 = api._canonical_segment_key(
        "stripchat::modelo::Sesion", "https://cdn.example/live.m3u8", 10,
        "https://cdn.example/seg10.mp4?token=aaa")
    k2 = api._canonical_segment_key(
        "stripchat::modelo::Sesion", "https://cdn.example/live.m3u8", 10,
        "https://cdn.example/seg10.mp4?token=bbb")
    k3 = api._canonical_segment_key(
        "stripchat::modelo::Sesion", "https://cdn.example/live.m3u8", 11,
        "https://cdn.example/seg11.mp4?token=bbb")
    assert k1 == k2
    assert k1 != k3
    assert "token" not in k1


def test_validacion_de_segmento_para_cache():
    import api

    fmp4 = bytes.fromhex("00000018667479706d703432") + b"x" * 200
    ts = (bytes([0x47]) + b"x" * 187) * 2
    assert api._segment_payload_ok(fmp4, "video/mp4")
    assert api._segment_payload_ok(ts, "video/mp2t")
    assert not api._segment_payload_ok(b"<html>" + b"x" * 400, "text/html")
    assert not api._segment_payload_ok(b"#EXTM3U" + b"x" * 400, "")
    assert not api._segment_payload_ok(b"x" * 50, "video/mp4")


def test_capacidad_explicita_de_segmentos_finitos():
    import api

    class Chat:
        media_needs_browser_tls = True

    class Strip:
        media_needs_browser_tls = False
        _browser_session = object()

    assert api._finite_segments_enabled(Chat()) is True
    assert api._finite_segments_enabled(Strip()) is False
