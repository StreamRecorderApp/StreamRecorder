"""Static regression checks for Palette command error handling.

The Svelte frontend has no unit-test runner in this repository, so this test
checks that every engine POST issued from the command palette handles a
rejected request (engine down) with the same user-facing notice instead of
leaving an unhandled promise rejection.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PALETTE = ROOT / "app" / "src" / "lib" / "Palette.svelte"


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_focus_clear_and_recover_temp_catch_engine_errors():
    lines = _lines(PALETTE)

    focus = [line for line in lines if 'action: "focus_clear"' in line]
    assert focus, "focus_clear command not found"
    for line in focus:
        assert ".catch(" in line, "focus_clear must catch engine-down errors"
        assert 't("common.engineDown")' in line, "focus_clear must show the engine-down notice"

    recover = [line for line in lines if '"/api/recover-temp"' in line]
    assert recover, "recover-temp command not found"
    for line in recover:
        assert ".catch(" in line, "recover-temp must catch engine-down errors"
        assert 't("common.engineDown")' in line, "recover-temp must show the engine-down notice"
