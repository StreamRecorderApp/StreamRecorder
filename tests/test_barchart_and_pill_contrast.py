"""Static regression checks for BarChart hover opacity and light online pill contrast.

The Svelte frontend has no unit-test runner in this repository, so these tests
inspect the real CSS rules and color values used by the app.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BAR_CHART = ROOT / "app" / "src" / "lib" / "BarChart.svelte"
APP_CSS = ROOT / "app" / "src" / "app.css"


def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _rules(css: str) -> list[tuple[str, str]]:
    css = _strip_comments(css)
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css)]


def _declarations(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in body.split(";"):
        if ":" not in part:
            continue
        name, value = part.split(":", 1)
        out[name.strip().lower()] = value.strip()
    return out


def _find_rule(css: str, selector: str) -> dict[str, str]:
    matches = [
        _declarations(body)
        for selectors, body in _rules(css)
        if any(s.strip() == selector for s in selectors.split(","))
    ]
    assert matches, f"CSS rule {selector!r} not found"
    merged: dict[str, str] = {}
    for decl in matches:
        merged.update(decl)
    return merged


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _luminance(rgb: tuple[int, int, int]) -> float:
    channels = []
    for c in rgb:
        s = c / 255
        channels.append(s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    a, b = _luminance(fg), _luminance(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _blend(fg: tuple[int, int, int], bg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    return tuple(round(alpha * f + (1 - alpha) * b) for f, b in zip(fg, bg))  # type: ignore[return-value]


def _parse_color(value: str, variables: dict[str, str]) -> tuple[int, int, int]:
    value = value.strip()
    m = re.fullmatch(r"var\((--[\w-]+)\)", value)
    if m:
        value = variables[m.group(1)]
    if value.startswith("#"):
        return _hex_rgb(value)
    m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)", value)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    raise AssertionError(f"Unsupported color value: {value!r}")


def _rgba_alpha(value: str) -> float:
    m = re.fullmatch(r"rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([\d.]+)\s*\)", value.strip())
    if not m:
        return 1.0
    return float(m.group(1))


def test_barchart_hover_opacity_only_attenuates_background():
    svelte = BAR_CHART.read_text(encoding="utf-8")
    m = re.search(r"<style>(.*?)</style>", svelte, flags=re.S)
    assert m, "BarChart.svelte has no style block"
    css = m.group(1)

    hl = _find_rule(css, ".col.hl")
    assert "opacity" not in hl, "highlight opacity must not attenuate the bar or tooltip"

    before = _find_rule(css, ".col.hl::before")
    assert "opacity" in before and float(before["opacity"]) < 1, "highlight background layer must be attenuated"
    assert "var(--hover)" in before.get("background", ""), "highlight layer must draw the hover color"

    bar = _find_rule(css, ".col.hl .bar")
    assert bar.get("opacity") == "1", "highlighted bar must stay fully opaque"
    assert bar.get("background") == "var(--blue)"
    assert int(bar.get("z-index", "0")) > 0, "highlighted bar must paint above the attenuated layer"

    tip = _find_rule(css, ".tip")
    assert "opacity" not in tip, "tooltip must stay fully opaque"


def test_light_online_pill_meets_aa_contrast():
    css = APP_CSS.read_text(encoding="utf-8")
    light_vars = _find_rule(css, 'html[data-theme="light"]')
    base_pill = _find_rule(css, ".pill.online")
    light_pill = _find_rule(css, 'html[data-theme="light"] .pill.online')

    color_value = light_pill.get("color", base_pill["color"])
    bg_value = light_pill.get("background", base_pill["background"])
    fg = _parse_color(color_value, light_vars)
    bg_color = _parse_color(bg_value, light_vars)
    alpha = _rgba_alpha(bg_value)

    for surface in ("--bg", "--panel", "--panel-2", "--panel-3"):
        parent = _parse_color(light_vars[surface], light_vars)
        blended = _blend(bg_color, parent, alpha)
        ratio = _contrast(fg, blended)
        assert ratio >= 4.5, f".pill.online contrast on light {surface} is {ratio:.2f}:1 (< 4.5:1)"
