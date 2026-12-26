import json
import time
from pathlib import Path

from web_panel import count_pending_merge_candidates


def _write_candidates(path: Path, items):
    path.write_text(json.dumps(items), encoding="utf-8")


def test_pending_merge_ignores_missing_and_gap_elapsed(tmp_path: Path):
    cand = tmp_path / ".render_candidates.json"
    old = tmp_path / "old.mp4"
    old.write_bytes(b"x")
    now = time.time()
    _write_candidates(cand, [
        {"path": str(old), "model": "chaturbate::m1", "start": now - 3600, "duration": 10},
        {"path": str(tmp_path / "gone.mp4"), "model": "chaturbate::m2", "start": now - 5, "duration": 10},
    ])

    assert count_pending_merge_candidates(cand, busy_models=set(), gap_minutes=10, now=now) == 0


def test_pending_merge_counts_within_gap_or_busy(tmp_path: Path):
    cand = tmp_path / ".render_candidates.json"
    recent = tmp_path / "recent.mp4"
    busy = tmp_path / "busy.mp4"
    recent.write_bytes(b"x")
    busy.write_bytes(b"x")
    now = time.time()
    _write_candidates(cand, [
        {"path": str(recent), "model": "chaturbate::m1", "start": now - 30, "duration": 10},
        {"path": str(busy), "model": "chaturbate::m2", "start": now - 3600, "duration": 10},
    ])

    # recent is within 10 min gap; busy model keeps it even though gap elapsed
    assert count_pending_merge_candidates(cand, busy_models={"chaturbate::m2"}, gap_minutes=10, now=now) == 2


def test_pending_merge_gap_zero_only_counts_busy(tmp_path: Path):
    cand = tmp_path / ".render_candidates.json"
    recent = tmp_path / "recent.mp4"
    recent.write_bytes(b"x")
    now = time.time()
    _write_candidates(cand, [
        {"path": str(recent), "model": "chaturbate::m1", "start": now - 30, "duration": 10},
    ])

    assert count_pending_merge_candidates(cand, busy_models=set(), gap_minutes=0, now=now) == 0
    assert count_pending_merge_candidates(cand, busy_models={"chaturbate::m1"}, gap_minutes=0, now=now) == 1


def test_pending_merge_bad_file_returns_zero(tmp_path: Path):
    cand = tmp_path / ".render_candidates.json"
    cand.write_text("{not json", encoding="utf-8")
    assert count_pending_merge_candidates(cand, busy_models=set(), gap_minutes=10) == 0
