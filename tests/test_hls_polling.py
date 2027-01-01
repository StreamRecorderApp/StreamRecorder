import asyncio
import os
import struct
from urllib.parse import urlsplit

import pytest

from platforms.base import BasePlatform


@pytest.fixture(autouse=True)
def _fake_public_dns(monkeypatch):
    """Los dominios .example de los tests no resuelven por DNS: se dan por públicos."""
    import platforms.base as base_module

    async def fake_safe(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("192.168.")

    monkeypatch.setattr(base_module, "safe_remote_url", fake_safe)


_SIMULATED_LATENCY = float(os.environ.get("STREAMRECORDER_HLS_TEST_LATENCY", "0") or 0)


async def _simulated_latency() -> None:
    """Retardo opcional por petición para reproducir runners lentos sin tocar la red."""
    if _SIMULATED_LATENCY > 0:
        await asyncio.sleep(_SIMULATED_LATENCY)


# Guardas anti-cuelgue (no son asserts de duración): la salida normal depende de eventos/archivos.
_POLL_TIMEOUT = 60.0
_DRAIN_TIMEOUT = 30.0


async def _run_poll_until(plat, playlist_url, video, stop_when, *,
                          grace_period: float = 60.0, poll_interval: float = 0.02,
                          **kwargs):
    """Lanza `_poll_playlist` y lo detiene cuando `stop_when()` se cumple.

    La condición de fin es determinista (archivos/estado), no el reloj ni la gracia.
    """
    stop = asyncio.Event()

    async def watcher() -> None:
        while not stop_when():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0)
        stop.set()

    watch_task = asyncio.create_task(watcher())
    try:
        return await asyncio.wait_for(
            plat._poll_playlist(
                playlist_url, video, grace_period=grace_period,
                poll_interval=poll_interval, stop_event=stop,
                drain_timeout=_DRAIN_TIMEOUT, **kwargs),
            timeout=_POLL_TIMEOUT)
    finally:
        watch_task.cancel()
        await asyncio.gather(watch_task, return_exceptions=True)


def _box(typ: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), typ) + payload


def _fmp4(tag: bytes = b"") -> bytes:
    """Fragmento fMP4 mínimo pero completo: styp + moof + mdat (>100 bytes)."""
    moof = _box(b"moof", _box(b"mfhd", b"\x00\x00\x00\x00" + struct.pack(">I", 1)))
    return _box(b"styp", b"msdh" + b"\x00" * 8) + moof + _box(b"mdat", (tag or b"x") * 120)


def _init() -> bytes:
    return _box(b"ftyp", b"iso6" + b"x" * 100) + _box(b"moov", b"y" * 100)


def _playlist(seqs: list[int], token: int = 0, with_init: bool = True,
              init_uri: str = "init.mp4") -> bytes:
    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:7",
        "#EXT-X-TARGETDURATION:2",
        f"#EXT-X-MEDIA-SEQUENCE:{seqs[0]}",
    ]
    if with_init:
        lines.append(f'#EXT-X-MAP:URI="{init_uri}"')
    for seq in seqs:
        lines.append("#EXTINF:2.0,")
        lines.append(f"seg{seq}.mp4?tok={token}")
    return ("\n".join(lines) + "\n").encode()


class _PollPlatform(BasePlatform):
    def __init__(self, handler):
        self.handler = handler
        self.headers = {}
        self.settings = {}
        self._mouflon_secret = None
        self.calls: list[str] = []
        self.in_flight = 0
        self.max_in_flight = 0
        self.gate: asyncio.Event | None = None

    async def get_stream_url(self, username: str) -> str | None:
        return None

    async def _media_fetch(self, url: str, headers=None, timeout=20):
        await _simulated_latency()
        self.calls.append(url)
        return await self.handler(url)


def test_descarga_en_paralelo_identifica_secuencia_y_no_repite(tmp_path, capsys):
    gate = asyncio.Event()

    async def handler(url: str):
        if url.endswith(".m3u8"):
            return 200, "application/vnd.apple.mpegurl", _playlist([1, 2, 3, 4, 5, 6])
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        plat.in_flight += 1
        plat.max_in_flight = max(plat.max_in_flight, plat.in_flight)
        if plat.in_flight >= 2:
            gate.set()
        try:
            await asyncio.wait_for(gate.wait(), timeout=10.0)
        except asyncio.TimeoutError:
            pass
        plat.in_flight -= 1
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(bytes([seq]))

    plat = _PollPlatform(handler)
    plat.gate = gate
    video = tmp_path / "Modelo-Stripchat-2026-12-24T10_00_00" / "video"
    expected = [video / "000000_init.mp4"] + [video / f"{i:06d}.mp4" for i in range(1, 7)]
    # El fin es determinista: cuando existen los 6 segmentos y el init, no la gracia.
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected), poll_interval=0.01))

    assert count == 6
    assert plat.max_in_flight >= 2  # no espera de una en una a que baje cada segmento
    assert (video / "000000_init.mp4").exists()
    assert [f.name for f in sorted(video.glob("*.mp4"))] == [
        "000000_init.mp4", "000001.mp4", "000002.mp4", "000003.mp4",
        "000004.mp4", "000005.mp4", "000006.mp4",
    ]
    out = capsys.readouterr().out
    assert "hueco de continuidad" not in out
    assert "perdido" not in out


def test_reintenta_token_nuevo_de_la_misma_secuencia(tmp_path, capsys):
    playlist_calls = 0

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            return 200, "application/vnd.apple.mpegurl", _playlist([20, 21], token=playlist_calls - 1)
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        if "seg21" in url and "tok=0" in url:
            return 503, "text/plain", b""
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(b"ok")

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Stripchat-session" / "video"
    expected = [video / "000000_init.mp4", video / "000001.mp4", video / "000002.mp4"]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected), poll_interval=0.08))

    assert count == 2
    assert any("seg21.mp4?tok=0" in u for u in plat.calls)
    assert any("seg21.mp4?tok=1" in u for u in plat.calls)
    assert (video / "000002.mp4").read_bytes() == _fmp4(b"ok")
    out = capsys.readouterr().out
    assert "recuperado tras 1 intento" in out
    assert "0 perdido(s)" in out


def test_secuencia_que_sale_de_la_lista_se_registra_como_hueco(tmp_path, capsys):
    playlist_calls = 0

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            start = 30 + min(playlist_calls - 1, 3)
            return 200, "application/vnd.apple.mpegurl", _playlist([start, start + 1, start + 2],
                                                                   token=playlist_calls)
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        if seq == 31:
            return 503, "text/plain", b""
        return 200, "video/mp4", _fmp4(str(seq).encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Stripchat-session" / "video"
    expected = [
        video / "000000_init.mp4", video / "000001.mp4", video / "000003.mp4",
        video / "000004.mp4", video / "000005.mp4", video / "000006.mp4",
    ]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected), poll_interval=0.02))

    assert count == 5
    assert not (video / "000002.mp4").exists()  # secuencia 31, hueco
    assert [f.name for f in sorted(video.glob("*.mp4")) if "_init" not in f.name] == [
        "000001.mp4", "000003.mp4", "000004.mp4", "000005.mp4", "000006.mp4",
    ]
    out = capsys.readouterr().out
    assert "[aviso] Modelo-Stripchat-session: hueco de continuidad en vídeo: falta el segmento 31" in out
    assert "5 segmento(s) descargado(s)" in out
    assert "1 perdido(s)" in out


def test_fragmento_truncado_se_rechaza_y_se_reintenta(tmp_path, capsys):
    playlist_calls = 0
    valid = _fmp4(b"completo")

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            return 200, "application/vnd.apple.mpegurl", _playlist([40], token=playlist_calls - 1)
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        if "tok=0" in url:
            # Cabecera de caja que declara más bytes de los recibidos
            return 200, "video/mp4", struct.pack(">I4s", 5000, b"moof") + b"x" * 120
        return 200, "video/mp4", valid

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Truncado" / "video"
    expected = [video / "000000_init.mp4", video / "000001.mp4"]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected), poll_interval=0.08))

    assert count == 1
    assert (video / "000001.mp4").read_bytes() == valid
    assert not list(video.glob("*.part"))
    out = capsys.readouterr().out
    assert "truncado" in out
    assert "recuperado tras 1 intento" in out


def test_init_reintenta_con_el_token_nuevo_de_la_lista(tmp_path, capsys):
    playlist_calls = 0

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            tok = 0 if playlist_calls == 1 else 1
            return 200, "application/vnd.apple.mpegurl", _playlist(
                [70, 71], token=tok, init_uri=f"init.mp4?tok={tok}")
        if "init.mp4" in url:
            if "tok=0" in url:
                return 503, "text/plain", b""
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(str(seq).encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Init" / "video"
    expected = [video / "000000_init.mp4", video / "000001.mp4", video / "000002.mp4"]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected), poll_interval=0.05))

    assert count == 2
    assert any("init.mp4?tok=0" in u for u in plat.calls)
    assert any("init.mp4?tok=1" in u for u in plat.calls)
    assert (video / "000000_init.mp4").read_bytes() == _init()
    out = capsys.readouterr().out
    assert "cambia la dirección del segmento de inicio" in out
    assert "no se pudo descargar el segmento de inicio" not in out


def test_playlist_que_retrocede_sigue_numerando_sin_pisar_archivos(tmp_path, capsys):
    playlist_calls = 0

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            seqs = [100, 101] if playlist_calls == 1 else [5, 6]
            return 200, "application/vnd.apple.mpegurl", _playlist(seqs, token=playlist_calls)
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(f"seq{seq}".encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Reinicio" / "video"
    expected = [video / "000000_init.mp4"] + [
        video / f"{i:06d}.mp4" for i in range(1, 5)
    ]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected) and playlist_calls >= 2,
        poll_interval=0.03))

    assert count == 4
    assert [f.name for f in sorted(video.glob("*.mp4")) if "_init" not in f.name] == [
        "000001.mp4", "000002.mp4", "000003.mp4", "000004.mp4",
    ]
    assert (video / "000001.mp4").read_bytes() == _fmp4(b"seq100")
    assert (video / "000003.mp4").read_bytes() == _fmp4(b"seq5")
    assert "retrocede a la secuencia 5" in capsys.readouterr().out


def test_al_cerrar_avisa_tambien_de_secuencias_que_no_se_llegaron_a_intentar(tmp_path, capsys):
    async def handler(url: str):
        if url.endswith(".m3u8"):
            return 200, "application/vnd.apple.mpegurl", _playlist(
                list(range(50, 58)), with_init=False)
        await asyncio.sleep(0.45)
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(str(seq).encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Lento" / "video"
    count = asyncio.run(asyncio.wait_for(plat._poll_playlist(
        "https://cdn.example/live.m3u8", video, grace_period=0.12, poll_interval=0.05,
        drain_timeout=_DRAIN_TIMEOUT), timeout=_POLL_TIMEOUT))

    out = capsys.readouterr().out
    assert count == 2  # solo caben 2 descargas a la vez
    assert "falta el segmento 52" in out
    assert "no se llegó a intentar" in out
    assert "6 perdido(s)" in out


def test_descarga_lenta_no_depende_de_la_gracia_ni_del_drenado(tmp_path, capsys, monkeypatch):
    """Regresión AM-07: con latencia simulada, el fin lo marcan los archivos esperados."""
    import sys

    monkeypatch.setattr(sys.modules[__name__], "_SIMULATED_LATENCY", 0.05)
    playlist_calls = 0

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            start = 10 + min(playlist_calls - 1, 2)
            return 200, "application/vnd.apple.mpegurl", _playlist([start, start + 1],
                                                                   token=playlist_calls)
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        if seq == 11:
            return 503, "text/plain", b""
        return 200, "video/mp4", _fmp4(str(seq).encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Lento-Hueco" / "video"
    expected = [
        video / "000000_init.mp4", video / "000001.mp4",
        video / "000003.mp4", video / "000004.mp4",
    ]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected), poll_interval=0.02))

    assert count == 3
    out = capsys.readouterr().out
    assert "falta el segmento 11" in out
    assert "1 perdido(s)" in out


def test_drenado_configurable_usa_el_timeout_indicado(tmp_path, monkeypatch):
    import platforms.base as base_module

    started = asyncio.Event()
    release = asyncio.Event()
    waited = asyncio.Event()
    recorded_timeouts: list[float | None] = []
    real_wait = base_module.asyncio.wait

    async def spy_wait(fs, *, timeout=None, **kwargs):
        recorded_timeouts.append(timeout)
        waited.set()
        return await real_wait(fs, timeout=timeout, **kwargs)

    monkeypatch.setattr(base_module.asyncio, "wait", spy_wait)

    async def handler(url: str):
        if url.endswith(".m3u8"):
            return 200, "application/vnd.apple.mpegurl", _playlist([1], with_init=False)
        started.set()
        await release.wait()
        return 200, "video/mp4", _fmp4(b"drenado")

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Drenado" / "video"

    async def run():
        stop = asyncio.Event()
        task = asyncio.create_task(plat._poll_playlist(
            "https://cdn.example/live.m3u8", video, grace_period=60.0,
            poll_interval=0.01, stop_event=stop, drain_timeout=12.5))
        await asyncio.wait_for(started.wait(), timeout=10.0)
        stop.set()
        await asyncio.wait_for(waited.wait(), timeout=10.0)
        release.set()
        return await asyncio.wait_for(task, timeout=10.0)

    count = asyncio.run(run())
    assert count == 1
    assert recorded_timeouts == [12.5]
    assert (video / "000001.mp4").read_bytes() == _fmp4(b"drenado")


def test_validacion_de_fragmentos(tmp_path):
    async def handler(url: str):
        if "truncado" in url:
            return 200, "video/mp4", struct.pack(">I4s", 4000, b"moof") + b"x" * 300
        if "html" in url:
            return 200, "video/mp4", b"<!DOCTYPE html><html>" + b"x" * 200
        if "tsmalo" in url:
            return 200, "video/mp2t", b"\x47" + b"x" * 400
        if "tsbueno" in url:
            return 200, "video/mp2t", (b"\x47" + b"x" * 187) * 3
        if "mp4bueno" in url:
            return 200, "video/mp4", _fmp4(b"z")
        return 404, "text/plain", b""

    plat = _PollPlatform(handler)

    def check(name: str, ext: str):
        return asyncio.run(plat._download_bytes_result(
            f"https://cdn.example/{name}", tmp_path / f"{name}{ext}"))

    ok, why = check("truncado", ".mp4")
    assert not ok and "truncado" in why
    assert not (tmp_path / "truncado.mp4").exists()
    assert not list(tmp_path.glob("*.part"))

    ok, why = check("html", ".mp4")
    assert not ok and "HTML" in why

    ok, why = check("tsmalo", ".ts")
    assert not ok and "MPEG-TS" in why
    assert check("tsbueno", ".ts")[0] is True
    assert check("mp4bueno", ".mp4")[0] is True


def test_token_caducado_en_lista_renueva_rapido_sin_esperar_la_gracia(tmp_path, capsys):
    async def run():
        playlist_calls = 0
        downloaded = 0
        segments_done = asyncio.Event()

        async def handler(url: str):
            nonlocal playlist_calls, downloaded
            if url.endswith(".m3u8"):
                playlist_calls += 1
                if playlist_calls == 1:
                    return 200, "application/vnd.apple.mpegurl", _playlist([1, 2])
                # Espera a que terminen los segmentos del primer refresco: así el
                # mensaje no depende de si el 403 llega antes que las descargas.
                await asyncio.wait_for(segments_done.wait(), timeout=10.0)
                return 403, "text/plain", b""
            if "init.mp4" in url:
                return 200, "video/mp4", _init()
            seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
            downloaded += 1
            if downloaded >= 2:
                segments_done.set()
            return 200, "video/mp4", _fmp4(str(seq).encode())

        plat = _PollPlatform(handler)
        video = tmp_path / "Modelo-Caducado" / "video"
        # Gracia enorme: si no renovara por el 403, la guarda haría fallar el test.
        return await asyncio.wait_for(plat._poll_playlist(
            "https://cdn.example/live.m3u8", video, grace_period=60.0, poll_interval=0.02,
            drain_timeout=_DRAIN_TIMEOUT), timeout=_POLL_TIMEOUT)

    count = asyncio.run(run())
    assert count == 2
    out = capsys.readouterr().out
    assert "se renueva el enlace de la emisión" in out


def test_cancelar_poll_playlist_cancela_hijos_y_limpia_part(tmp_path):
    """Al cancelar la captura no pueden quedar descargas hijas escribiendo ni .part."""
    from platforms.base import BasePlatform

    started = asyncio.Event()
    release = asyncio.Event()
    child_tasks = []

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self._mouflon_secret = None

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            await _simulated_latency()
            if url.endswith(".m3u8"):
                return 200, "application/vnd.apple.mpegurl", _playlist([10, 11])
            if "init.mp4" in url:
                return 200, "video/mp4", _init()
            started.set()
            await release.wait()
            return 0, "", b""

    plat = Plat()
    video = tmp_path / "Modelo-Cancel" / "video"

    async def run():
        task = asyncio.create_task(plat._poll_playlist(
            "https://cdn.example/live.m3u8", video, grace_period=60, poll_interval=0.01))
        await asyncio.wait_for(started.wait(), timeout=10.0)
        # deja un .part simulado como el que habría a mitad de escritura
        (video / "000001.mp4.part").write_bytes(b"parcial")
        child_tasks.extend(list(asyncio.all_tasks()))
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        # el hijo no debe seguir vivo después de cancelar al padre
        current = asyncio.current_task()
        leftovers = [t for t in asyncio.all_tasks()
                     if t is not current and not t.done() and t is not task]
        return leftovers, list(video.glob("*.part"))

    leftovers, parts = asyncio.run(run())
    assert leftovers == []
    assert parts == []


def test_cancelar_descarga_a_mitad_descarta_part(tmp_path, monkeypatch):
    import threading
    import platforms.base as base_module
    from platforms.base import BasePlatform

    started = threading.Event()
    release = threading.Event()
    real_replace = base_module.os.replace

    def blocking_replace(src, dst):
        started.set()
        release.wait(timeout=2.0)
        real_replace(src, dst)

    monkeypatch.setattr(base_module.os, "replace", blocking_replace)

    class Plat(BasePlatform):
        def __init__(self):
            self.headers = {}
            self._mouflon_secret = None

        async def get_stream_url(self, username):
            return None

        async def _media_fetch(self, url, headers=None, timeout=20):
            await _simulated_latency()
            return 200, "video/mp4", _fmp4(b"ok")

    plat = Plat()
    dest = tmp_path / "000001.mp4"

    async def run():
        task = asyncio.create_task(plat._download_bytes_result("https://cdn.example/seg.mp4", dest))
        while not started.is_set():
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.sleep(0.05)
        assert not task.done()  # espera a que termine el hilo de escritura
        release.set()
        try:
            await task
        except asyncio.CancelledError:
            pass
        else:
            raise AssertionError("se esperaba CancelledError")

    asyncio.run(run())
    assert not list(tmp_path.glob("*.part"))
    assert dest.read_bytes() == _fmp4(b"ok")


def test_403_antes_del_primer_segmento_pide_enlace_nuevo_rapido(tmp_path, capsys):
    calls = 0

    async def handler(url: str):
        nonlocal calls
        if url.endswith(".m3u8"):
            calls += 1
            return 403, "text/plain", b""
        return 200, "video/mp4", _fmp4(b"x")

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-403" / "video"
    outcome: dict = {}
    # Gracia enorme: si esperara la gracia en vez de renovar al segundo 403,
    # la guarda anti-cuelgue haría fallar el test.
    count = asyncio.run(asyncio.wait_for(plat._poll_playlist(
        "https://cdn.example/live.m3u8", video, grace_period=60.0, poll_interval=0.01,
        outcome=outcome, drain_timeout=_DRAIN_TIMEOUT), timeout=_POLL_TIMEOUT))
    assert count == 0
    assert calls == 2  # no espera los 5 errores ni la gracia entera
    assert outcome["expired"] is True
    out = capsys.readouterr().out
    assert "se pide un enlace nuevo" in out


def test_424_tambien_renueva_rapido(tmp_path):
    calls = 0

    async def handler(url: str):
        nonlocal calls
        if url.endswith(".m3u8"):
            calls += 1
            if calls == 1:
                return 200, "application/vnd.apple.mpegurl", _playlist([1, 2])
            return 424, "text/plain", b""
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(str(seq).encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-424" / "video"
    outcome: dict = {}
    count = asyncio.run(asyncio.wait_for(plat._poll_playlist(
        "https://cdn.example/live.m3u8", video, grace_period=60.0, poll_interval=0.01,
        outcome=outcome, drain_timeout=_DRAIN_TIMEOUT), timeout=_POLL_TIMEOUT))
    assert count == 2
    assert outcome["expired"] is True


def test_un_200_html_entre_403_no_resetea_la_caducidad(tmp_path):
    calls = 0

    async def handler(url: str):
        nonlocal calls
        if url.endswith(".m3u8"):
            calls += 1
            if calls == 1:
                return 200, "application/vnd.apple.mpegurl", _playlist([1, 2])
            if calls == 3:
                return 200, "text/html", b"<html>WAF</html>"
            return 403, "text/plain", b""
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(str(seq).encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-HTML" / "video"
    outcome: dict = {}
    count = asyncio.run(asyncio.wait_for(plat._poll_playlist(
        "https://cdn.example/live.m3u8", video, grace_period=60.0, poll_interval=0.01,
        outcome=outcome, drain_timeout=_DRAIN_TIMEOUT), timeout=_POLL_TIMEOUT))
    assert count == 2
    assert calls == 4  # lista ok, 403, 200 inválido, 403
    assert outcome["expired"] is True


def test_stop_event_despierta_esperas_de_master_o_anuncio(tmp_path):
    fetched = asyncio.Event()

    async def handler(url: str):
        fetched.set()
        return 200, "application/vnd.apple.mpegurl", (
            b"#EXTM3U\\n#EXT-X-STREAM-INF:BANDWIDTH=1\\n360.m3u8\\n")

    async def run():
        plat = _PollPlatform(handler)
        stop = asyncio.Event()
        task = asyncio.create_task(plat._poll_playlist(
            "https://cdn.example/master.m3u8", tmp_path / "video",
            grace_period=60, poll_interval=60.0, stop_event=stop))
        await asyncio.wait_for(fetched.wait(), timeout=10.0)
        stop.set()
        # Con poll_interval 60 s, terminar aquí solo es posible si stop_event despierta la espera.
        await asyncio.wait_for(task, timeout=10.0)

    asyncio.run(run())


def test_200_invalido_repetido_abandona_pronto(tmp_path):
    calls = 0

    async def handler(url: str):
        nonlocal calls
        calls += 1
        return 200, "text/html", b"<html>no hls</html>"

    plat = _PollPlatform(handler)
    # Gracia enorme: abandonar tras 5 respuestas inválidas no depende del reloj.
    count = asyncio.run(asyncio.wait_for(plat._poll_playlist(
        "https://cdn.example/live.m3u8", tmp_path / "video",
        grace_period=60, poll_interval=0.01), timeout=_POLL_TIMEOUT))
    assert count == 0
    assert calls == 5


def test_init_resolution_se_ejecuta_fuera_del_bucle(tmp_path, monkeypatch):
    import asyncio
    import threading
    import platforms.base as base_module

    seen_threads = []
    checked = asyncio.Event()

    def fake_init(data):
        seen_threads.append(threading.current_thread().name)
        try:
            checked.set()
        except Exception:
            pass
        return None

    monkeypatch.setattr(base_module, "init_resolution", fake_init)

    async def handler(url: str):
        if url.endswith(".m3u8"):
            return 200, "application/vnd.apple.mpegurl", _playlist([1])
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        if "seg1" in url:
            return 200, "video/mp4", _fmp4(b"x")
        return 404, "text/plain", b""

    async def run():
        plat = _PollPlatform(handler)
        video = tmp_path / "Modelo-Init" / "video"
        expected = [video / "000000_init.mp4", video / "000001.mp4"]
        await _run_poll_until(
            plat, "https://cdn.example/live.m3u8", video,
            lambda: all(p.exists() for p in expected), poll_interval=0.02,
            expected_resolution=(1280, 720))
        try:
            await asyncio.wait_for(checked.wait(), timeout=10.0)
        except asyncio.TimeoutError:
            pass

    asyncio.run(run())
    assert seen_threads
    assert all(name != "MainThread" for name in seen_threads)


def test_salto_gigante_de_secuencia_no_bloquea_ni_crea_estados(tmp_path, capsys):
    calls = 0

    async def handler(url: str):
        nonlocal calls
        if url.endswith(".m3u8"):
            calls += 1
            if calls == 1:
                return 200, "application/vnd.apple.mpegurl", _playlist([1, 2])
            return 200, "application/vnd.apple.mpegurl", _playlist([1_000_000])
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(str(seq).encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Salto" / "video"
    expected = [video / "000000_init.mp4"] + [
        video / f"{i:06d}.mp4" for i in range(1, 4)
    ]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected), poll_interval=0.02))
    assert count == 3
    out = capsys.readouterr().out
    assert "salto grande" in out
    assert "999997" in out
    files = sorted(f.name for f in video.glob("*.mp4") if "_init" not in f.name)
    assert files == ["000001.mp4", "000002.mp4", "000003.mp4"]


def _ts_packet() -> bytes:
    return bytes([0x47]) + b"\x00" * 187


def test_clasifica_ts_fmp4_por_la_ruta_y_no_por_la_query(tmp_path, capsys):
    from platforms.base import _init_extension, _is_fmp4_url

    assert _init_extension("https://cdn.example/init.ts?tok=clip.mp4") == ".ts"
    assert _init_extension("https://cdn.example/init.mp4?tok=clip.ts") == ".mp4"
    assert _is_fmp4_url("https://cdn.example/seg1.ts?tok=clip.mp4") is False
    assert _is_fmp4_url("https://cdn.example/seg1.m4s?tok=clip.ts") is True

    async def handler(url: str):
        path = url.split("?", 1)[0]
        if path.endswith(".m3u8"):
            body = "\n".join([
                "#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:2",
                "#EXT-X-MEDIA-SEQUENCE:1",
                "#EXTINF:2.0,", "seg1.ts?tok=clip.mp4",
            ]) + "\n"
            return 200, "application/vnd.apple.mpegurl", body.encode()
        if path.endswith(".ts"):
            return 200, "video/mp2t", _ts_packet() * 2
        return 404, "text/plain", b""

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Stripchat-ts" / "video"
    ts_file = video / "000001.ts"
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: ts_file.exists(), poll_interval=0.02))
    assert count == 1
    assert ts_file.read_bytes() == _ts_packet() * 2
    assert not (video / "000001.mp4").exists()


def test_cancelar_sondeo_con_inicio_en_curso_no_deja_tareas_ni_part(tmp_path):
    init_started = asyncio.Event()
    release = asyncio.Event()

    async def handler(url: str):
        if url.endswith(".m3u8"):
            return 200, "application/vnd.apple.mpegurl", _playlist([1, 2])
        if "init.mp4" in url:
            init_started.set()
            await release.wait()
            return 200, "video/mp4", _init()
        return 200, "video/mp4", _fmp4(b"x")

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Cancel" / "video"

    async def run():
        task = asyncio.create_task(plat._poll_playlist(
            "https://cdn.example/live.m3u8", video, grace_period=60.0, poll_interval=0.02))
        await asyncio.wait_for(init_started.wait(), timeout=10.0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        release.set()
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert not list(video.glob("*.part"))


def test_descarga_rechaza_tamano_excesivo_y_tipos_no_multimedia(tmp_path, monkeypatch):
    import platforms.base as base_module

    async def handler(url: str):
        if "grande" in url:
            return 200, "video/mp4", _fmp4(b"z" * 600)
        if "json" in url:
            return 200, "application/json", b'{"error":"no"}' * 30
        if "htmlespaciado" in url:
            return 200, "video/mp4", b"  \\n<!DOCTYPE html><html>" + b"x" * 100
        if "texto" in url:
            return 200, "text/plain", b"x" * 300
        return 200, "video/mp4", _fmp4(b"ok")

    plat = _PollPlatform(handler)
    monkeypatch.setattr(base_module, "MAX_SEGMENT_BYTES", 500)

    def check(name: str, ext: str = ".mp4"):
        dest = tmp_path / f"{name}{ext}"
        ok, why = asyncio.run(plat._download_bytes_result(
            f"https://cdn.example/{name}", dest))
        assert not ok, name
        assert not dest.exists()
        return why

    assert "demasiado grande" in check("grande")
    assert "no multimedia" in check("json")
    assert "no multimedia" in check("texto")
    assert "HTML" in check("htmlespaciado")
    assert not list(tmp_path.glob("*.part"))
    ok, why = asyncio.run(plat._download_bytes_result(
        "https://cdn.example/ok", tmp_path / "ok.mp4"))
    assert ok and why == ""


def test_descarga_reutiliza_el_directorio_sin_recrearlo(tmp_path, monkeypatch):
    from pathlib import Path

    async def handler(url: str):
        return 200, "video/mp4", _fmp4(b"ok")

    plat = _PollPlatform(handler)
    dest_dir = tmp_path / "video"
    dest_dir.mkdir()
    calls = []
    real_mkdir = Path.mkdir

    def spy_mkdir(self, *args, **kwargs):
        calls.append(str(self))
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", spy_mkdir)
    for i in (1, 2, 3):
        ok, why = asyncio.run(plat._download_bytes_result(
            f"https://cdn.example/seg{i}.mp4", dest_dir / f"{i:06d}.mp4"))
        assert ok, why
    assert calls == []  # el directorio ya existe y se reutiliza

    new_dir = tmp_path / "nuevo"
    for i in (1, 2):
        ok, why = asyncio.run(plat._download_bytes_result(
            f"https://cdn.example/seg{i}.mp4", new_dir / f"{i:06d}.mp4"))
        assert ok, why
    assert calls.count(str(new_dir)) == 1  # se crea una sola vez


def test_refresco_atrasado_de_la_lista_se_ignora(tmp_path, capsys):
    playlist_calls = 0
    requested_segments = []

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            seqs = [100, 101] if playlist_calls == 1 else (
                [99, 100] if playlist_calls == 2 else [102, 103])
            return 200, "application/vnd.apple.mpegurl", _playlist(seqs, token=playlist_calls)
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        requested_segments.append(seq)
        return 200, "video/mp4", _fmp4(f"seq{seq}".encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Atrasada" / "video"
    expected = [video / "000000_init.mp4"] + [
        video / f"{i:06d}.mp4" for i in range(1, 5)
    ]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected) and playlist_calls >= 3,
        poll_interval=0.03))
    assert count == 4
    assert 99 not in requested_segments
    assert sorted(f.name for f in video.glob("*.mp4") if "_init" not in f.name) == [
        "000001.mp4", "000002.mp4", "000003.mp4", "000004.mp4",
    ]
    assert (video / "000003.mp4").read_bytes() == _fmp4(b"seq102")
    out = capsys.readouterr().out
    assert "llega atrasada" in out
    assert "retrocede" not in out


def test_sin_media_sequence_token_rotatorio_no_duplica_segmentos(tmp_path):
    playlist_calls = 0
    segment_calls = []

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            tok = playlist_calls
            body = "\n".join([
                "#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-TARGETDURATION:2",
                f'#EXT-X-MAP:URI="init.mp4?tok={tok}"',
                "#EXTINF:2.0,", f"seg1.mp4?tok={tok}",
                "#EXTINF:2.0,", f"seg2.mp4?tok={tok}",
            ]) + "\n"
            return 200, "application/vnd.apple.mpegurl", body.encode()
        if "init.mp4" in url:
            return 200, "video/mp4", _init()
        segment_calls.append(url)
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(f"seg{seq}".encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Anon" / "video"
    expected = [video / "000000_init.mp4", video / "000001.mp4", video / "000002.mp4"]
    count = asyncio.run(_run_poll_until(
        plat, "https://cdn.example/live.m3u8", video,
        lambda: all(p.exists() for p in expected) and playlist_calls >= 2,
        poll_interval=0.02))
    assert count == 2
    assert playlist_calls >= 2
    assert len(segment_calls) == 2  # el token nuevo no se toma por otro segmento
    assert sorted(f.name for f in video.glob("*.mp4") if "_init" not in f.name) == [
        "000001.mp4", "000002.mp4",
    ]


def test_cambio_de_inicio_cancela_la_descarga_obsoleta(tmp_path):
    old_started = asyncio.Event()
    old_canceled = asyncio.Event()
    release = asyncio.Event()
    playlist_calls = 0

    async def handler(url: str):
        nonlocal playlist_calls
        if url.endswith(".m3u8"):
            playlist_calls += 1
            uri = "init.mp4?tok=old" if playlist_calls == 1 else "init.mp4?tok=new"
            return 200, "application/vnd.apple.mpegurl", _playlist(
                [1, 2], token=playlist_calls, init_uri=uri)
        if "init.mp4" in url:
            if "tok=old" in url:
                old_started.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    old_canceled.set()
                    raise
                return 200, "video/mp4", _init()
            return 200, "video/mp4", _init()
        seq = int(url.split("seg", 1)[1].split(".mp4", 1)[0])
        return 200, "video/mp4", _fmp4(f"seq{seq}".encode())

    plat = _PollPlatform(handler)
    video = tmp_path / "Modelo-Init-Cambio" / "video"

    async def run():
        stop = asyncio.Event()
        task = asyncio.create_task(plat._poll_playlist(
            "https://cdn.example/live.m3u8", video, grace_period=60.0,
            poll_interval=0.02, stop_event=stop, drain_timeout=_DRAIN_TIMEOUT))
        await asyncio.wait_for(old_started.wait(), timeout=10.0)

        async def wait_new_init() -> None:
            while not (video / "000000_init.mp4").exists():
                await asyncio.sleep(0.01)

        await asyncio.wait_for(wait_new_init(), timeout=_POLL_TIMEOUT)
        init_ok = (video / "000000_init.mp4").exists()
        old_was_canceled = old_canceled.is_set()
        stop.set()
        await asyncio.wait_for(task, timeout=_POLL_TIMEOUT)
        release.set()
        return init_ok, old_was_canceled

    init_ok, old_was_canceled = asyncio.run(run())
    assert init_ok
    assert old_was_canceled
    assert not list(video.glob("*.part"))
