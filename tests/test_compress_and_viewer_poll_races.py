"""Static regression checks for compression and live viewer poll races.

The Svelte frontend has no unit-test runner in this repository, so these tests
verify the lifecycle invariants directly in the component sources:

- LibraryView.compressSelected must keep polling even when the first status
  request fails, and must never create an interval after unmount.
- LiveViewer.openCell runs across several awaits and must not recreate the
  alive-poll interval after closeAll() or after the component is destroyed.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIBRARY_VIEW = ROOT / "app" / "src" / "lib" / "views" / "LibraryView.svelte"
LIVE_VIEWER = ROOT / "app" / "src" / "lib" / "LiveViewer.svelte"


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


def test_library_compress_tracking_does_not_depend_on_first_poll_success():
    source = _source(LIBRARY_VIEW)
    body = _function_body(source, "compressSelected")
    assert "comp?.running" not in body, "timer must not depend on a successful first poll"
    assert "startCompPoll(seq)" in body
    assert body.index("startCompPoll(seq)") < body.index("await pollCompress(seq)")

    start = _function_body(source, "startCompPoll")
    assert "setInterval" in start
    assert "destroyed" in start
    assert "seq !== compSeq" in start, "stale start must not recreate the interval"
    assert "comp?.running" not in start


def test_library_compress_poll_guards_unmount_and_stops_architecture():
    source = _source(LIBRARY_VIEW)
    poll = _function_body(source, "pollCompress")
    assert "destroyed" in poll
    assert "seq !== compSeq" in poll

    clear = _function_body(source, "clearCompPoll")
    assert "clearInterval(compTimer)" in clear
    assert "compTimer = null" in clear

    stop = _function_body(source, "stopCompPoll")
    assert "clearCompPoll()" in stop
    assert "compSeq++" in stop

    destroy_block = source[source.index("onDestroy("):]
    destroy_block = destroy_block[:destroy_block.index("});") + 3]
    assert "destroyed = true" in destroy_block
    assert "stopCompPoll()" in destroy_block


def test_live_viewer_open_cell_cannot_recreate_poll_after_close_or_unmount():
    source = _source(LIVE_VIEWER)
    open_cell = _function_body(source, "openCell")

    first_await = open_cell.index("await ")
    assert "destroyed" in open_cell[:first_await]
    assert "liveGen" in open_cell[:first_await]

    after_get = open_cell[open_cell.index("await get"):]
    assert "destroyed" in after_get and "liveGen" in after_get
    assert "isClosed(c)" in after_get

    tick_at = open_cell.index("await tick()")
    after_tick = open_cell[tick_at:]
    poll_at = after_tick.index("setInterval")
    guard = after_tick[:poll_at]
    assert "destroyed" in guard and "liveGen" in guard and "isClosed(c)" in guard

    close_all = _function_body(source, "closeAll")
    assert "liveGen++" in close_all
    assert 'status = "closed"' in close_all

    destroy_block = source[source.index("onDestroy("):]
    destroy_block = destroy_block[:destroy_block.index("});") + 3]
    assert "destroyed = true" in destroy_block
    assert "liveGen++" in destroy_block
    assert "poll = null" in destroy_block
