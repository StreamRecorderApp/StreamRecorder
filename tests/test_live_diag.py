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


def test_reap_remux_no_corta_easystream_mientras_reemplaza_parte(tmp_path):
    import time
    from types import SimpleNamespace

    async def run():
        session = "Modelo-AmateurTV-2026-12-31T05_00_00+01_00"
        key = "amateurtv::Modelo"
        rkey = (key, session)
        out = tmp_path / "remux"
        out.mkdir()
        (out / "index.m3u8").write_text("#EXTM3U\n", encoding="utf-8")

        old_proc = SimpleNamespace(returncode=0)
        new_proc = SimpleNamespace(returncode=None)
        feed_gate = asyncio.Event()

        async def feed():
            await feed_gate.wait()

        feed_task = asyncio.create_task(feed())
        r = {
            "proc": old_proc, "feed": feed_task, "dir": out, "log": None,
            "last_seen": time.time(),
        }
        remuxes = {rkey: r}
        mgr = SimpleNamespace(
            live_urls={key: ("url", {}, object())},
            session_dirs={key: tmp_path / session},
        )
        (tmp_path / session).mkdir()

        reap = asyncio.create_task(api._reap_remux(rkey, r, remuxes, mgr, poll=0.01))
        # ffmpeg viejo muerto y ffmpeg nuevo aún en spawn (feed vivo): no debe cortar.
        await asyncio.sleep(0.06)
        assert remuxes.get(rkey) is r
        assert out.exists()
        assert not feed_task.cancelled()

        # El nuevo proceso ya está vivo y el reemplazo ha terminado: sigue sin cortar.
        r["proc"] = new_proc
        new_proc.returncode = None
        await asyncio.sleep(0.06)
        assert remuxes.get(rkey) is r
        assert out.exists()

        # Ahora muere el proceso nuevo y el feed termina de verdad: el reap sí cierra.
        new_proc.returncode = 0
        feed_gate.set()
        await feed_task
        await asyncio.wait_for(reap, timeout=2.0)
        assert rkey not in remuxes
        assert not out.exists()

    asyncio.run(run())


def test_reap_remux_cierra_remux_normal_al_morir_ffmpeg(tmp_path):
    import time
    from types import SimpleNamespace

    async def run():
        out = tmp_path / "remux"
        out.mkdir()
        (out / "index.m3u8").write_text("#EXTM3U\n", encoding="utf-8")
        proc = SimpleNamespace(returncode=0)
        r = {
            "proc": proc, "feed": None, "dir": out, "log": None,
            "last_seen": time.time(),
        }
        rkey = ("chaturbate::Modelo", "Sesion")
        remuxes = {rkey: r}
        mgr = SimpleNamespace(live_urls={}, session_dirs={})
        await asyncio.wait_for(
            api._reap_remux(rkey, r, remuxes, mgr, poll=0.01), timeout=2.0,
        )
        assert rkey not in remuxes
        assert not out.exists()

    asyncio.run(run())


def test_live_playlist_expired_solo_para_enlaces_caducados():
    for code in (401, 403, 404, 410, 424):
        assert api._live_playlist_expired(f"HTTP {code}") is True
    assert api._live_playlist_expired("HTTP 503") is False
    assert api._live_playlist_expired("sin respuesta (red o tiempo de espera)") is False


def test_visor_exige_extm3u_en_listas_y_cacheadas():
    assert api._is_hls_playlist("#EXTM3U\n#EXTINF:2,\nseg.ts\n")
    assert api._is_hls_playlist(chr(0xFEFF) + " \n#EXTM3U\n")
    assert not api._is_hls_playlist("<html>#EXTM3U</html>")
    assert not api._is_hls_playlist("")
    assert not api._is_hls_playlist(None)

    async def html_fetch(url: str) -> str:
        return "<html>bloqueado</html>"

    assert asyncio.run(api._live_playlists_usable(
        html_fetch, "https://cdn.example/video.m3u8", None)) is False


def test_visor_resuelve_lista_media_una_sola_vez(monkeypatch):
    async def yes(url):
        return True

    monkeypatch.setattr(api, "_safe_remote_url", yes)
    calls = []

    class Conn:
        headers = {}

        async def _media_fetch(self, url, headers=None, timeout=10):
            calls.append(url)
            return 200, "application/vnd.apple.mpegurl", b"#EXTM3U\n#EXTINF:2,\nseg.ts\n"

    e = {"connector": Conn(), "url": "https://cdn.example/video.m3u8"}
    first = asyncio.run(api._resolve_live_playlist(e))
    assert first is not None
    assert first[0] == "https://cdn.example/video.m3u8"
    assert first[1].startswith("#EXTM3U")
    assert first[2] == ""
    assert e["resolved"] is True
    assert asyncio.run(api._resolve_live_playlist(e)) is None
    assert calls == ["https://cdn.example/video.m3u8"]


def test_visor_resuelve_lista_maestra_y_guarda_audio_y_secreto(monkeypatch):
    async def yes(url):
        return True

    monkeypatch.setattr(api, "_safe_remote_url", yes)
    from platforms.base import PlaylistResolution

    calls = []

    class Conn:
        headers = {}

        async def _media_fetch(self, url, headers=None, timeout=10):
            calls.append(url)
            return 200, "application/vnd.apple.mpegurl", (
                b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow.m3u8\n")

        async def _resolve_playlists(self, url, text):
            return PlaylistResolution(
                "https://cdn.example/low.m3u8",
                "https://cdn.example/audio.m3u8",
                [{"url": "https://cdn.example/low.m3u8", "audio_url": "https://cdn.example/audio.m3u8"}],
                True, mouflon_secret="sec",
            )

    e = {"connector": Conn(), "url": "https://cdn.example/master.m3u8"}
    assert asyncio.run(api._resolve_live_playlist(e)) is None
    assert e["url"] == "https://cdn.example/low.m3u8"
    assert e["audio"] == "https://cdn.example/audio.m3u8"
    assert e["mouflon_secret"] == "sec"
    assert e["resolved"] is True
    assert calls == ["https://cdn.example/master.m3u8"]


def test_visor_lista_html_no_se_da_por_resuelta(monkeypatch):
    async def yes(url):
        return True

    monkeypatch.setattr(api, "_safe_remote_url", yes)
    class Conn:
        headers = {}

        async def _media_fetch(self, url, headers=None, timeout=10):
            return 200, "text/html", b"<html><body>error</body></html>" * 10

    e = {"connector": Conn(), "url": "https://cdn.example/video.m3u8"}
    first = asyncio.run(api._resolve_live_playlist(e))
    assert first is not None
    assert first[1] == ""
    assert "#EXTM3U" in first[2]
    assert not e.get("resolved")


def test_visor_distingue_desconexion_del_cliente_y_estado_upstream():
    class ClientConnectionResetError(Exception):
        pass

    assert api._is_client_disconnect(ConnectionResetError())
    assert api._is_client_disconnect(BrokenPipeError())
    assert api._is_client_disconnect(ConnectionAbortedError())
    assert api._is_client_disconnect(ClientConnectionResetError())
    assert not api._is_client_disconnect(TimeoutError())
    assert api._upstream_status_reason(404) == "HTTP 404"
    assert "sin respuesta" in api._upstream_status_reason(0)
