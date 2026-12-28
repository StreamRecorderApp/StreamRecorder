"""Avisos del proxy del Visor en directo: identifican modelo/sesión y no inundan el registro."""
import asyncio

import api


def test_cached_live_playlists_validates_video_and_audio():
    calls = []

    async def fetch(url: str) -> str:
        calls.append(url)
        return "" if "audio" in url else "#EXTM3U\n"

    assert asyncio.run(api._live_playlists_usable(
        fetch, "https://cdn.example/video.m3u8", "https://cdn.example/audio.m3u8")) is False
    assert calls == ["https://cdn.example/video.m3u8", "https://cdn.example/audio.m3u8"]

    calls.clear()

    async def all_ok(url: str) -> str:
        calls.append(url)
        return "#EXTM3U\n"

    assert asyncio.run(api._live_playlists_usable(
        all_ok, "https://cdn.example/video.m3u8", "https://cdn.example/audio.m3u8")) is True
    assert asyncio.run(api._live_playlists_usable(
        all_ok, "https://cdn.example/video.m3u8", None)) is True
    assert asyncio.run(api._live_playlists_usable(all_ok, "", None)) is False


def test_live_playlist_aborts_fast_on_expired_url():
    assert api._live_playlist_should_abort("HTTP 404", 1) is True
    assert api._live_playlist_should_abort("HTTP 424", 1) is True
    assert api._live_playlist_should_abort("HTTP 503", 1) is False
    assert api._live_playlist_should_abort("HTTP 503", 3) is True
    assert api._live_playlist_should_abort("sin respuesta (red o tiempo de espera)", 2) is False
    assert api._live_playlist_should_abort("sin respuesta (red o tiempo de espera)", 3) is True


def test_live_label_incluye_modelo_y_sesion():
    e = {"key": "stripchat::Modelo", "session": "Modelo-Stripchat-2026-12-24T10_00_00"}
    assert api._live_label(e) == (
        "stripchat::Modelo [Modelo-Stripchat-2026-12-24T10_00_00]"
    )
    assert api._live_label({"key": "x"}) == "x"
    assert api._live_label({}) == "?"


def test_live_diag_agrupa_fallos_y_avisa_recuperacion(capsys):
    e = {"key": "stripchat::Modelo", "session": "Sesion"}
    api._live_diag(e, "segmento", False, "HTTP 503", now=100.0)
    out = capsys.readouterr().out
    assert "[!] Visor en directo (stripchat::Modelo [Sesion]): fallo en segmento: HTTP 503" in out

    api._live_diag(e, "segmento", False, "HTTP 503", now=105.0)
    assert capsys.readouterr().out == ""

    api._live_diag(e, "segmento", False, "HTTP 503", now=116.0)
    out = capsys.readouterr().out
    assert "fallo nº 3" in out

    api._live_diag(e, "segmento", True)
    out = capsys.readouterr().out
    assert "segmento vuelve a responder tras 3 fallo(s)" in out

    api._live_diag(e, "segmento", True)
    assert capsys.readouterr().out == ""


def test_live_diag_separa_por_tipo_de_peticion(capsys):
    e = {"key": "stripchat::Modelo", "session": "Sesion"}
    api._live_diag(e, "lista de vídeo", False, "HTTP 403", now=100.0)
    api._live_diag(e, "segmento", False, "HTTP 502", now=100.0)
    out = capsys.readouterr().out
    assert "fallo en lista de vídeo: HTTP 403" in out
    assert "fallo en segmento: HTTP 502" in out
    assert e["diag"]["lista de vídeo"]["fails"] == 1
    assert e["diag"]["segmento"]["fails"] == 1


def test_remux_tail_resume_el_registro_de_ffmpeg(tmp_path):
    log = tmp_path / "ffmpeg.log"
    log.write_bytes(b"Error opening input\nsecond line\n")
    with open(log, "ab") as f:
        r = {"log": f}
        assert api._remux_tail(r) == "Error opening input second line"
    assert api._remux_tail({"log": None}) == "sin registro de ffmpeg"
    empty = tmp_path / "vacio.log"
    empty.write_bytes(b"")
    with open(empty, "ab") as f:
        assert api._remux_tail({"log": f}) == "sin errores en el registro de ffmpeg"


def test_live_playlist_expired_solo_para_enlaces_caducados():
    for code in (401, 403, 404, 410, 424):
        assert api._live_playlist_expired(f"HTTP {code}") is True
    assert api._live_playlist_expired("HTTP 503") is False
    assert api._live_playlist_expired("sin respuesta (red o tiempo de espera)") is False
