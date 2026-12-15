"""A scan may not quit with web batches unsearched (2026-12-13: it stopped after 1 of 7)."""
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_task  # noqa: E402
import scout_queries as sq  # noqa: E402

OK = {"status": "ok", "duration_s": 600, "text": "", "rid": 1}


def test_pending_shrinks_as_batches_are_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(sq, "RUNS", tmp_path)
    d = date(2026, 12, 13)
    assert sq.pending(3, d) == ["1", "2", "3", "jobs"]
    sq.mark_done(1, 9, 3, d)
    sq.mark_done("jobs", 0, 3, d)
    assert sq.pending(3, d) == ["2", "3"]
    assert sq.pending(3, date(2026, 12, 14)) == ["1", "2", "3", "jobs"]  # new day starts over
    with pytest.raises(ValueError):
        sq.mark_done(8, 1, 3, d)


def _setup(monkeypatch, states, result=OK):
    calls, states = [], iter(states)
    monkeypatch.setattr(run_task, "_pending", lambda: next(states))
    monkeypatch.setattr(run_task.jarvis_run, "run", lambda p, **k: calls.append((p, k)) or result)
    return calls


def test_sent_back_until_done(monkeypatch):
    calls = _setup(monkeypatch, [["2", "jobs"], []])
    res, left = run_task.finish_batches(OK, 14400, 600, "scout")
    assert len(calls) == 1 and "2, jobs" in calls[0][0] and left == []
    assert calls[0][1]["timeout"] == 13800 and res["duration_s"] == 1200


def test_never_loops_forever(monkeypatch):
    calls = _setup(monkeypatch, [["2"]] * 9)
    _, left = run_task.finish_batches(OK, 14400, 600, "scout")
    assert len(calls) == run_task.MAX_FINISH_ROUNDS and left == ["2"]


def test_not_sent_back_when_failed_or_out_of_time(monkeypatch):
    calls = _setup(monkeypatch, [["2"], ["2"]])
    run_task.finish_batches(OK | {"status": "error"}, 14400, 600, "scout")
    run_task.finish_batches(OK | {"duration_s": 14000}, 14400, 600, "scout")
    assert calls == []


def test_packets_sent_back_until_built(monkeypatch):
    calls = _setup(monkeypatch, [])
    states = iter([["a-1", "b-2"], []])
    monkeypatch.setattr(run_task, "_unpacked", lambda: next(states))
    res, left = run_task.finish_packets(OK, 14400, 600, "scout")
    assert len(calls) == 1 and "a-1, b-2" in calls[0][0] and left == [] and res["duration_s"] == 1200


def test_needs_packet_picks_open_70_plus_only(monkeypatch):
    import tracker
    monkeypatch.setattr(tracker, "today", lambda: date(2026, 12, 14))
    row = {"id": "x", "role": "IAM Intern", "status": "found", "fit_score": "70", "employer_url": "https://x",
           "deadline": "", "posted_date": "2026-12-01"}
    assert tracker.needs_packet([row]) == [row]
    for bad in ({"fit_score": "69"}, {"fit_score": ""}, {"status": "prepared"}, {"employer_url": ""},
                {"deadline": "2026-12-13"}, {"posted_date": "2026-09-01"}):
        assert tracker.needs_packet([row | bad]) == []
