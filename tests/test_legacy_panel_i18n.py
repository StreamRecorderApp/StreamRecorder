"""El panel web antiguo también se sirve entero en inglés (y en cualquier catálogo)."""
import asyncio
from html.parser import HTMLParser
import re
import tempfile
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from core import i18n
from core.config_manager import ConfigManager
from core.session_manager import SessionManager
import web_panel as wp


SPANISH = re.compile(
    r"[áéíóúñ¿¡]|\b(no se|no hay|sin |archivo|carpeta|modelo|modelos|lista|grabaci|"
    r"vídeo|motor|sesión|puede|debe|error al|ajustes|guardar|borrar|cargar|empezar|"
    r"detener|vigilancia|búsqueda|configuración|aviso|avisos|reanudar|pausar|quitar|"
    r"duración|tamaño|códec|días|libres|reproducir|último|ayer|hoy)\b",
    re.I,
)


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        for key, value in attrs:
            if key in ("title", "placeholder", "aria-label", "alt", "data-confirm") and value:
                self.parts.append(value)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


def _panel_html(lang: str) -> str:
    async def run() -> str:
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "temp").mkdir()
            (base / "out").mkdir()
            cm = ConfigManager(base / "config.yaml")
            cm.data["paths"]["temp_dir"] = str(base / "temp")
            cm.data["paths"]["output_dir"] = str(base / "out")
            cm.data["paths"]["ffmpeg_path"] = "ffmpeg"
            mgr = SessionManager(asyncio.Queue())
            app = wp.create_web_app(cm, mgr, asyncio.Queue())
            i18n.set_language(lang)
            async with TestClient(TestServer(app)) as client:
                resp = await client.get("/")
                return await resp.text()

    before = i18n.get_language()
    try:
        return asyncio.run(run())
    finally:
        i18n.set_language(before)


def test_legacy_panel_has_no_spanish_text_in_english():
    html = _panel_html("en")
    parser = _VisibleText()
    parser.feed(html)
    bad = [part for part in parser.parts if len(part) > 2 and SPANISH.search(part)]
    assert bad == []
    # Los textos dinámicos de JS (confirmaciones, avisos, textos de biblioteca) también
    for match in re.finditer(r"(?:confirm|alert|textContent|innerHTML)\s*[=(]\s*([`\"'])(.*?)\1",
                             html, re.S):
        text = match.group(2)
        if len(text) < 120:
            assert not SPANISH.search(text), text
