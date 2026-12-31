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
    assert "defaultPrevented" in handler, "ModelView lightbox must ignore handled key events"
    assert "app.confirm" in handler, "ModelView lightbox must not act while a confirm dialog is open"
    assert "app.popup" in handler, "ModelView lightbox must not act while a popup menu is open"
    lines = handler.splitlines()
    guard_line = next(i for i, line in enumerate(lines) if "defaultPrevented" in line)
    confirm_line = next(i for i, line in enumerate(lines) if "app.confirm" in line)
    popup_line = next(i for i, line in enumerate(lines) if "app.popup" in line)
    escape_line = next(i for i, line in enumerate(lines) if '"Escape"' in line)
    assert guard_line < escape_line
    assert confirm_line < escape_line
    assert popup_line < escape_line
    assert "mediaOpen = null" in handler
    assert "stepMedia(-1)" in handler and "stepMedia(1)" in handler
