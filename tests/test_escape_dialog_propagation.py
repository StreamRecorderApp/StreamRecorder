"""Static regression checks for Escape handling in the confirmation dialog.

The Svelte frontend has no unit-test runner in this repository, so these tests
verify the invariants that keep a handled Escape key from reaching the player,
live viewer or library view underneath an open dialog.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIALOGS = ROOT / "app" / "src" / "lib" / "Dialogs.svelte"
PLAYER = ROOT / "app" / "src" / "lib" / "Player.svelte"
LIVE_VIEWER = ROOT / "app" / "src" / "lib" / "LiveViewer.svelte"
LIBRARY_VIEW = ROOT / "app" / "src" / "lib" / "views" / "LibraryView.svelte"
MODEL_VIEW = ROOT / "app" / "src" / "lib" / "views" / "ModelView.svelte"


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _function_body(text: str, name: str) -> str:
    match = re.search(rf"(?:async\s+)?function\s+{re.escape(name)}\s*\(", text)
    assert match, f"function {name} not found"
    open_brace = text.index("{", match.end())
    depth = 0
    for index in range(open_brace, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace + 1:index]
    raise AssertionError(f"unterminated body for {name}")


def test_dialog_stops_escape_from_reaching_other_window_listeners():
    body = _function_body(_source(DIALOGS), "onKey")
    escape_line = next(line for line in body.splitlines() if 'e.key === "Escape"' in line)
    assert "preventDefault()" in escape_line
    assert "stopImmediatePropagation()" in escape_line
    assert escape_line.index("preventDefault()") < escape_line.index("stopImmediatePropagation()")
    assert escape_line.index("stopImmediatePropagation()") < escape_line.index("answer(false)")


def test_views_ignore_events_already_handled_by_a_dialog():
    for path in (PLAYER, LIVE_VIEWER, LIBRARY_VIEW):
        body = _function_body(_source(path), "onKey")
        assert "defaultPrevented" in body, f"{path.name} must ignore handled key events"


def test_model_view_lightbox_ignores_handled_events_and_open_dialogs():
    text = _source(MODEL_VIEW)
    match = re.search(r"<svelte:window\s+onkeydown=\{(.*?)\}\s*/>", text, re.S)
    assert match, "ModelView must keep its window keydown handler"
    handler = match.group(1)
    lines = [line.strip() for line in handler.splitlines() if line.strip()]
    handled_line = next(
        (i for i, line in enumerate(lines) if "ev.defaultPrevented" in line), None
    )
    assert handled_line is not None, "ModelView lightbox must ignore handled key events"
    assert re.search(r"if\s*\(\s*ev\.defaultPrevented\s*\)\s*return\s*;", lines[handled_line])
    guard_line = next(
        (i for i, line in enumerate(lines) if "!mediaOpen" in line and "app.confirm" in line),
        None,
    )
    assert guard_line is not None, "ModelView lightbox must keep its guard before acting"
    guard = lines[guard_line]
    for condition in ("!mediaOpen", "app.confirm", "app.popup", "app.palette", "ev.isComposing"):
        assert condition in guard, f"ModelView lightbox guard must include {condition}"
    assert "return" in guard, "ModelView lightbox guard must exit the handler"
    escape_line = next(i for i, line in enumerate(lines) if '"Escape"' in line)
    arrow_left_line = next(i for i, line in enumerate(lines) if '"ArrowLeft"' in line)
    arrow_right_line = next(i for i, line in enumerate(lines) if '"ArrowRight"' in line)
    assert handled_line < guard_line < escape_line < arrow_left_line < arrow_right_line
    assert re.search(r'if\s*\(\s*ev\.key === "Escape"\s*\)\s*mediaOpen = null', lines[escape_line])
    assert "stepMedia(-1)" in lines[arrow_left_line]
    assert "stepMedia(1)" in lines[arrow_right_line]
