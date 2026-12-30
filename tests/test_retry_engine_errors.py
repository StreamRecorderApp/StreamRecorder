"""Static regression checks for engine restart error handling.

The Svelte frontend has no unit-test runner in this repository and the Tauri
commands need a full desktop build, so these tests inspect the sources:
- `retryEngine()` must catch a rejected `restart_engine` invocation and show
  the blocker again with the retry button available.
- `restart_engine` must not report success when a restart is already running,
  otherwise callers treat it as completed and ping the old engine.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "app" / "src" / "routes" / "+page.svelte"
LIB_RS = ROOT / "app" / "src-tauri" / "src" / "lib.rs"
LOCALES = ROOT / "app" / "src" / "lib" / "locales"


def _retry_engine_body() -> str:
    text = PAGE.read_text(encoding="utf-8")
    match = re.search(r"async function retryEngine\(\)\s*\{(.*?)\n  \}", text, re.S)
    assert match, "retryEngine() not found"
    return match.group(1)


def test_retry_engine_catches_restart_rejection():
    body = _retry_engine_body()
    assert 'invoke("restart_engine")' in body
    assert "catch" in body, "retryEngine must handle a rejected restart_engine"
    assert "app.engineError" in body.split("catch", 1)[1], (
        "retryEngine must set app.engineError on failure so the retry button stays visible"
    )


def test_restart_engine_rejects_when_already_restarting():
    text = LIB_RS.read_text(encoding="utf-8")
    match = re.search(
        r"if\s+app\.state::<AppState>\(\)\.restarting\.swap\(true,\s*Ordering::SeqCst\)\s*\{(.*?)\n\s*\}",
        text,
        re.S,
    )
    assert match, "restart_engine concurrency guard not found"
    branch = match.group(1)
    assert "Err(" in branch, "a concurrent restart must not return Ok"
    assert "Ok(" not in branch, "a concurrent restart must not look like success"


def test_restarting_error_code_is_translated():
    code = "engine.restarting"
    for name in ("es.ts", "en.ts"):
        text = (LOCALES / name).read_text(encoding="utf-8")
        assert f'"{code}"' in text, f"{name} must translate {code}"
    lib_text = LIB_RS.read_text(encoding="utf-8")
    assert f'"{code}"' in lib_text
