# core/i18n.py
"""Textos de la app en varios idiomas.

El castellano es el idioma original: en el código las cadenas se escriben en
español y se traducen con los catálogos de `core/locales/<código>.json`
(clave: texto en castellano; valor: traducción). Para añadir un idioma basta con
crear `core/locales/<código>.json` con las mismas claves que `en.json`; no hace
falta tocar el código. El inglés es el idioma de reserva.

`tr(texto, **vars)` sustituye los marcadores `{nombre}`. Además de traducir las
plantillas que se pasan tal cual desde el código, reconoce textos ya formateados
(«En directo, pero está en privado: ...») y traduce sus partes variables.
"""
from __future__ import annotations

import contextvars
import html as _html
import json
import locale
import os
from pathlib import Path
import re
from html.parser import HTMLParser

SOURCE_LANG = "es"
FALLBACK_LANG = "en"
DEFAULT_LANG = SOURCE_LANG
LOCALES_DIR = Path(__file__).resolve().parent / "locales"
_LANG_CODE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})?$")
# Nombres de idioma que devuelve locale.getlocale() en algunos sistemas (sobre todo Windows)
_LOCALE_NAMES = {
    "spanish": "es", "espanol": "es", "español": "es",
    "english": "en", "french": "fr", "francais": "fr", "français": "fr",
    "german": "de", "deutsch": "de", "italian": "it", "italiano": "it",
    "portuguese": "pt", "portugues": "pt", "português": "pt",
}


def _read_catalogs() -> dict[str, dict[str, str]]:
    catalogs: dict[str, dict[str, str]] = {}
    if not LOCALES_DIR.is_dir():
        return catalogs
    for path in sorted(LOCALES_DIR.glob("*.json")):
        code = path.stem.strip().lower()
        if not _LANG_CODE.match(code):
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict):
            catalogs[code] = {
                str(key): str(value) for key, value in raw.items()
                if isinstance(key, str) and isinstance(value, str)
            }
    return catalogs


CATALOGS: dict[str, dict[str, str]] = _read_catalogs()
# Alias del catálogo inglés (compatibilidad y depuración)
EN: dict[str, str] = CATALOGS.get(FALLBACK_LANG, {})
SUPPORTED: tuple[str, ...] = tuple(sorted({SOURCE_LANG, *CATALOGS.keys()}))


def reload_catalogs() -> tuple[str, ...]:
    """Relee `core/locales/*.json` (útil al añadir un idioma en caliente y en pruebas)."""
    global CATALOGS, EN, SUPPORTED
    CATALOGS = _read_catalogs()
    EN = CATALOGS.get(FALLBACK_LANG, {})
    SUPPORTED = tuple(sorted({SOURCE_LANG, *CATALOGS.keys()}))
    _PATTERNS.clear()
    return SUPPORTED

_lang = DEFAULT_LANG
_request_lang: contextvars.ContextVar[str | None] = contextvars.ContextVar("sr_lang", default=None)


def normalize_lang(value: object) -> str | None:
    """'ES', 'es-ES', 'en_US'... -> código soportado; None si no se reconoce."""
    code = str(value or "").strip().lower().replace("_", "-")
    if not code:
        return None
    if code == SOURCE_LANG or code in CATALOGS:
        return code
    base = code.split("-", 1)[0]
    if base == SOURCE_LANG or base in CATALOGS:
        return base
    return None


def set_language(value: object) -> str:
    """Idioma general del motor (el que usa la app de escritorio)."""
    global _lang
    _lang = normalize_lang(value) or DEFAULT_LANG
    return _lang


def _windows_locale_name() -> str:
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, len(buf)):
            return buf.value
    except Exception:
        pass
    return ""


def system_language() -> str:
    """Idioma inicial cuando aún no hay uno guardado: el del sistema si tiene catálogo;
    castellano si el sistema está en castellano; inglés en el resto de casos."""
    name = _windows_locale_name() if os.name == "nt" else ""
    if not name:
        try:
            name = locale.getlocale()[0] or ""
        except Exception:
            pass
    if not name:
        name = os.environ.get("LANG") or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or ""
    if not name:
        try:
            import ctypes
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            try:
                name = locale.windows_locale.get(lang_id, "")
            except Exception:
                name = ""
            if not name:
                code = "es" if (lang_id & 0x3FF) == 0x0A else FALLBACK_LANG
                return code if normalize_lang(code) else DEFAULT_LANG
        except Exception:
            return FALLBACK_LANG if normalize_lang(FALLBACK_LANG) else DEFAULT_LANG
    raw = str(name).replace(".", "_")
    if "_" in raw:
        head, tail = raw.split("_", 1)
        # En Windows: "Spanish_Spain", "French_France"...; en Unix: "es_ES", "fr_FR"...
        mapped = _LOCALE_NAMES.get(head.lower())
        if mapped:
            code = normalize_lang(mapped)
            if code:
                return code
        raw = f"{head}-{tail.replace('_', '-')}"
    code = normalize_lang(raw)
    if code:
        return code
    mapped = _LOCALE_NAMES.get(str(name).lower())
    if mapped:
        code = normalize_lang(mapped)
        if code:
            return code
    return FALLBACK_LANG if normalize_lang(FALLBACK_LANG) else DEFAULT_LANG


def init_language(state_file: str | Path = "app_state.json") -> str:
    """Fija el idioma del motor leyendo el guardado por la app o, en el primer
    arranque, el del sistema. Se llama antes de imprimir las líneas de inicio."""
    saved: str | None = None
    try:
        from core.app_state import AppState
        saved = AppState(state_file).language
    except Exception:
        pass
    return set_language(saved or system_language())


def get_language() -> str:
    """Idioma de la petición en curso, o el general si no hay ninguna."""
    return _request_lang.get() or _lang


def set_request_language(value: object) -> contextvars.Token | None:
    """Fija el idioma de una petición (cabecera X-SR-Lang o parámetro lang)."""
    code = normalize_lang(value)
    if code is None:
        return None
    return _request_lang.set(code)


def reset_request_language(token: contextvars.Token | None) -> None:
    if token is not None:
        try:
            _request_lang.reset(token)
        except (ValueError, RuntimeError):
            pass


_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::[^}]*)?\}")
_PATTERNS: dict[str, list[tuple[re.Pattern, str, list[str]]]] = {}


class _Keep(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _format(template: str, values: dict) -> str:
    if not values:
        return template
    try:
        return template.format_map(_Keep(values))
    except (ValueError, IndexError, KeyError):
        return template


def _fill(template: str, values: dict) -> str:
    """Sustituye {nombre} (con o sin formato) por el texto ya formateado."""
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), m.group(0))), template)


def _patterns(lang: str) -> list[tuple[re.Pattern, str, list[str]]]:
    cached = _PATTERNS.get(lang)
    if cached is not None:
        return cached
    compiled: list[tuple[re.Pattern, str, list[str]]] = []
    catalog = CATALOGS.get(lang) or {}
    for source, target in catalog.items():
        if "{" not in source:
            continue
        names: list[str] = []
        out: list[str] = []
        pos = 0
        found = list(_PLACEHOLDER.finditer(source))
        for idx, m in enumerate(found):
            out.append(re.escape(source[pos:m.start()]))
            # El último marcador puede quedar vacío ("...pausado.{tail}").
            out.append(f"(?P<g{idx}>.*)" if idx == len(found) - 1 else f"(?P<g{idx}>.+?)")
            names.append(m.group(1))
            pos = m.end()
        out.append(re.escape(source[pos:]))
        try:
            rx = re.compile("".join(out), re.S)
        except re.error:
            continue
        compiled.append((rx, target, names))
    # Las plantillas más largas primero: "Añadido {n} a «x»" antes que "Añadido {n}".
    compiled.sort(key=lambda item: len(item[0].pattern), reverse=True)
    _PATTERNS[lang] = compiled
    return compiled


_DISK_WARNING = re.compile(r"^Grabación pausada por poco espacio \(mínimo ([\d.,]+) GB\): (.*)$", re.S)
_DISK_ITEM = re.compile(r"^(.+?) \((grabaciones|temporales)\): ([\d.,]+) GB libres$")
_DISK_PREFIX_KEY = "Grabación pausada por poco espacio (mínimo {min_free:.0f} GB): "
_DISK_ITEM_KEY = "{drive} ({label}): {gb:.1f} GB libres"


def _disk_warning(text: str, catalog: dict[str, str]) -> str | None:
    """Aviso de disco compuesto: «... : Disco (grabaciones): 3.2 GB libres; ...»."""
    m = _DISK_WARNING.match(text)
    if m is None:
        return None
    prefix_tpl = catalog.get(_DISK_PREFIX_KEY)
    item_tpl = catalog.get(_DISK_ITEM_KEY)
    if not prefix_tpl or not item_tpl:
        return None
    parts = []
    for item in m.group(2).split("; "):
        mi = _DISK_ITEM.match(item)
        if mi is None:
            parts.append(item)
            continue
        label_src = mi.group(2)
        label = catalog.get(label_src, label_src)
        parts.append(_fill(item_tpl, {
            "drive": mi.group(1), "label": label, "gb": mi.group(3),
        }))
    return _fill(prefix_tpl, {"min_free": m.group(1)}) + "; ".join(parts)


def _translate_with(lang: str, source: str, values: dict) -> str | None:
    catalog = CATALOGS.get(lang)
    if not catalog:
        return None
    disk = _disk_warning(source, catalog)
    if disk is not None:
        return disk
    target = catalog.get(source)
    if target is not None and ("{" not in source or values):
        return _format(target, values)
    for rx, template, names in _patterns(lang):
        m = rx.fullmatch(source)
        if m is not None:
            captured = {name: m.group(f"g{i}") for i, name in enumerate(names)}
            return _fill(template, captured)
    return None


def tr(text: object, /, **values) -> str:
    """Traduce al idioma en curso. Sin traducción conocida, deja el texto tal cual.

    `text` es solo posicional: así una plantilla puede usar `{text}` y recibir
    `text=...` como valor sin chocar con el nombre del parámetro.
    """
    source = str(text)
    if not source:
        return source
    lang = normalize_lang(get_language()) or DEFAULT_LANG
    if lang == SOURCE_LANG:
        return _format(source, values)
    for code in (lang, FALLBACK_LANG):
        if code == SOURCE_LANG:
            continue
        result = _translate_with(code, source, values)
        if result is not None:
            return result
    return _format(source, values)


# ------------------------------------------------------- traducción de HTML
# Para el panel web antiguo: en vez de envolver cada etiqueta del HTML en tr(),
# se traduce el HTML ya generado (nodos de texto y atributos visibles). Lo que no
# esté en el catálogo se queda igual.
_TRANSLATABLE_ATTRS = {"title", "placeholder", "aria-label", "alt"}
_JS_LITERAL = re.compile(r"""(?P<q>['"`])(?P<body>(?:\\.|(?!\1).)*)\1""")


def tr_js(source: str) -> str:
    """Traduce literales de texto de un <script> (solo frases del catálogo)."""
    lang = normalize_lang(get_language()) or DEFAULT_LANG
    if lang == SOURCE_LANG or not source:
        return source
    catalog = CATALOGS.get(lang) or CATALOGS.get(FALLBACK_LANG) or {}

    def one(m: re.Match) -> str:
        body = m.group("body")
        if len(body) < 6 or " " not in body or "${" in body:
            return m.group(0)
        if not body[:1].isupper() and body[:1] not in "¿<[":
            return m.group(0)
        target = catalog.get(body)
        if target is None:
            target = EN.get(body)
        if target is None:
            return m.group(0)
        quote = m.group("q")
        target = target.replace("\\", "\\\\")
        if quote == "`":
            target = target.replace("`", "\\`").replace("${", "\\${")
        else:
            target = target.replace(quote, "\\" + quote)
        return quote + target + quote

    out = _JS_LITERAL.sub(one, source)
    # Plantillas con partes variables (${...}): se sustituyen como texto completo.
    merged = {**EN, **catalog}
    for spanish, translated in merged.items():
        if "${" in spanish and spanish in out:
            out = out.replace(spanish, translated)
    return out


class _HtmlTranslator(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self.raw = 0  # dentro de <script>/<style>: solo se traducen los textos del script
        self.script = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.raw += 1
        if tag == "script":
            self.script += 1
        self.out.append(self._tag(tag, attrs, False))

    def handle_startendtag(self, tag, attrs):
        self.out.append(self._tag(tag, attrs, True))

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.raw:
            self.raw -= 1
        if tag == "script" and self.script:
            self.script -= 1
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.raw and data.strip():
            lead = data[: len(data) - len(data.lstrip())]
            tail = data[len(data.rstrip()):]
            data = lead + tr(data.strip()) + tail
        elif self.script:
            data = tr_js(data)
        self.out.append(data)

    def handle_entityref(self, name):
        self.out.append(f"&{name};")

    def handle_charref(self, name):
        self.out.append(f"&#{name};")

    def handle_comment(self, data):
        self.out.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.out.append(f"<!{decl}>")

    def handle_pi(self, data):
        self.out.append(f"<?{data}>")

    def unknown_decl(self, data):
        self.out.append(f"<![{data}]>")

    def _tag(self, tag, attrs, closed):
        parts = [tag]
        for key, value in attrs:
            if value is None:
                parts.append(key)
                continue
            if key in _TRANSLATABLE_ATTRS:
                value = tr(value)
            parts.append(f'{key}="{_html.escape(value, quote=True)}"')
        return "<" + " ".join(parts) + (" />" if closed else ">")


def tr_html(source: str) -> str:
    """Traduce un HTML al idioma en curso (texto y atributos visibles)."""
    lang = normalize_lang(get_language()) or DEFAULT_LANG
    if lang == SOURCE_LANG or not source:
        return source
    parser = _HtmlTranslator()
    try:
        parser.feed(source)
        parser.close()
    except Exception:
        return source
    return "".join(parser.out)
