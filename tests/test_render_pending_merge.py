import json
import time
from pathlib import Path

from web_panel import count_pending_merge_candidates, pending_merge_candidates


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


def test_pending_merge_candidates_exposes_what_is_waiting(tmp_path: Path):
    cand = tmp_path / ".render_candidates.json"
    video = tmp_path / "CHATURBATE_[m1]_[2026-12-27T00_29_22+01_00].mp4"
    video.write_bytes(b"x")
    now = time.time()
    _write_candidates(cand, [{
        "path": str(video), "model": "chaturbate::m1", "start": now - 120, "duration": 10,
        "session": "m1-Chaturbate-2026-12-27T00_29_22+01_00",
        "username": "m1", "platform": "Chaturbate",
    }])

    items = pending_merge_candidates(cand, busy_models=set(), gap_minutes=10, now=now)

    assert len(items) == 1
    assert items[0]["username"] == "m1"
    assert items[0]["platform"] == "Chaturbate"
    assert items[0]["session"] == "m1-Chaturbate-2026-12-27T00_29_22+01_00"
    assert 0 < items[0]["remaining"] <= 600


def test_pending_merge_no_toca_el_disco_para_el_estado(tmp_path: Path, monkeypatch):
    cand = tmp_path / ".render_candidates.json"
    video = tmp_path / "no-existe-en-destino.mp4"
    now = time.time()
    _write_candidates(cand, [{
        "path": str(video), "model": "chaturbate::m1", "start": now - 120,
        "duration": 10, "session": "m1-Chaturbate-2026-12-27T00_29_22+01_00",
    }])

    def boom(_self):
        raise AssertionError("no debe comprobar Path.exists en la construcción del estado")

    monkeypatch.setattr(Path, "exists", boom)
    items = pending_merge_candidates(
        cand, busy_models={"chaturbate::m1"}, gap_minutes=0, now=now,
        check_exists=False,
    )
    assert len(items) == 1


def test_pending_merge_bad_file_returns_zero(tmp_path: Path):
    cand = tmp_path / ".render_candidates.json"
    cand.write_text("{not json", encoding="utf-8")
    assert count_pending_merge_candidates(cand, busy_models=set(), gap_minutes=10) == 0
