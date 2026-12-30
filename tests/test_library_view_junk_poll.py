"""Static regression checks for LibraryView junk polling lifecycle.

The Svelte frontend has no unit-test runner in this repository, so these tests
verify the invariants that prevent the orphan interval and the shared request
sequence race directly in the component source.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIBRARY_VIEW = ROOT / "app" / "src" / "lib" / "views" / "LibraryView.svelte"


def _source() -> str:
    return LIBRARY_VIEW.read_text(encoding="utf-8")


def _function_body(text: str, name: str) -> str:
    match = re.search(rf"(?:async\s+)?function\s+{re.escape(name)}\s*\(", text)
    assert match, f"function {name} not found in LibraryView.svelte"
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


def test_junk_fetch_uses_an_independent_sequence_counter():
    body = _function_body(_source(), "junkFetch")
    assert "reqSeq" not in body, "junk polling must not invalidate normal library/list loads"
    assert "junkSeq" in body


def test_leaving_junk_mode_stops_the_poll_everywhere():
    source = _source()
    for name in ("openList", "backToAll", "setView", "pickModel", "openJunk"):
        assert "stopJunkPoll()" in _function_body(source, name), f"{name} must stop junk polling"
    clear_body = _function_body(source, "clearJunkPoll")
    assert "clearInterval(junkPoll)" in clear_body
    assert "junkPoll = null" in clear_body
    stop_body = _function_body(source, "stopJunkPoll")
    assert "clearJunkPoll()" in stop_body
    assert "junkSeq++" in stop_body


def test_destroy_guards_and_cleanup_prevent_orphan_poll_after_unmount():
    source = _source()
    open_junk = _function_body(source, "openJunk")
    first_await = open_junk.index("await ")
    assert open_junk.index("stopJunkPoll()") < first_await, "poll must be cleared before awaiting the scan start"
    assert "destroyed" in open_junk
    assert "seq !== junkSeq" in open_junk or "seq !== junkSeq" in _function_body(source, "junkFetch")
    assert "destroyed" in _function_body(source, "junkFetch")

    destroy_block = source[source.index("onDestroy("):]
    destroy_block = destroy_block[:destroy_block.index("});") + 3]
    assert "destroyed = true" in destroy_block
    assert "stopJunkPoll()" in destroy_block
