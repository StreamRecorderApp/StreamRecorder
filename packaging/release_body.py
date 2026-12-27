#!/usr/bin/env python3
"""Genera el cuerpo Markdown de una release de GitHub con selector de idioma.

GitHub no permite JavaScript ni formularios en las notas de una release, pero sí
`<details>` con el mismo atributo `name`: se comportan como un acordeón exclusivo.
El inglés queda abierto por defecto y al pulsar «Español» (o el idioma que sea) se
cierra el inglés y se muestra la traducción.

Uso:
    python packaging/release_body.py latest.json > body.md
    python packaging/release_body.py notes.md > body.md
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

LANG_MARK = re.compile(r"^<!--\s*lang:([a-z]{2}(?:-[a-z0-9]+)?)\s*-->$", re.I)
LANG_LABELS = {
    "en": "English",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
    "it": "Italiano",
    "pt": "Português",
    "nl": "Nederlands",
    "pl": "Polski",
    "ru": "Русский",
}
PRIMARY_LANG = "en"


def split_language_sections(notes: str) -> dict[str, str]:
    """Devuelve {código_idioma: markdown} a partir de las marcas `<!-- lang:xx -->`."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in (notes or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = LANG_MARK.match(line.strip())
        if m:
            current = m.group(1).lower()
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return {code: "\n".join(lines).strip() for code, lines in sections.items() if "\n".join(lines).strip()}


def release_body(notes: str) -> str:
    """Markdown de la release con English abierto y el resto en pestañas desplegables."""
    sections = split_language_sections(notes)
    if not sections:
        return (notes or "").strip()
    primary = PRIMARY_LANG if PRIMARY_LANG in sections else next(iter(sections))
    order = [primary, *[code for code in sections if code != primary]]
    blocks = []
    for code in order:
        content = sections[code]
        label = LANG_LABELS.get(code, code.upper())
        open_attr = " open" if code == primary else ""
        blocks.append(
            f'<details{open_attr} name="lang">\n'
            f"<summary>{label}</summary>\n\n"
            f"{content}\n\n"
            "</details>"
        )
    return "\n\n".join(blocks)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    raw = Path(sys.argv[1]).read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except ValueError:
        notes = raw
    else:
        notes = str(data.get("notes") or "") if isinstance(data, dict) else raw
    print(release_body(notes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
