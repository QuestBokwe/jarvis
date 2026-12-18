"""Memory is checked when agents start, one scan and one task worker at a time, exact script permissions (2026-12-18)."""
import json
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import jarvis_run  # noqa: E402
import lock  # noqa: E402
import notify  # noqa: E402
import run_task  # noqa: E402
import runlog  # noqa: E402
import taskq  # noqa: E402


@pytest.fixture
def scan(monkeypatch, tmp_path):
    """A scan with no network and no Claude. Free memory is 4.8 GB until the long searches end, then `after`."""
    import applied
    import discover
    s = {"free": 4.8, "after": 0.6, "prompts": []}
    monkeypatch.setattr(run_task, "ROOT", tmp_path)
    monkeypatch.setenv("JARVIS_AGENTS", "5")
    monkeypatch.setenv("JARVIS_AUTO_AGENTS", "0")
    monkeypatch.setattr(run_task, "free_memory_gb", lambda: s["free"])
    monkeypatch.setattr(run_task, "prefetch", lambda: s.update(free=s["after"]))
    monkeypatch.setattr(run_task, "_pending", lambda: ["2"])
    monkeypatch.setattr(run_task, "_unpacked", lambda: ["a", "b"])
    monkeypatch.setattr(run_task, "_employers", lambda: [])
    monkeypatch.setattr(run_task, "HUNT_DAYS", tuple(range(7)))
    monkeypatch.setattr(runlog, "mark_stale", lambda *a: 0)
    monkeypatch.setattr(notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(applied, "relevel", lambda rows: [])
    for name in ("saved_links", "list_links", "added"):
        monkeypatch.setattr(discover, name, lambda *a: [])
    monkeypatch.setattr(discover, "run", lambda *a: None)
    monkeypatch.setattr(discover, "report", lambda r: "")

    def claude(prompt, *a, **k):
        s["prompts"].append(prompt)
        return {"status": "ok", "text": "", "duration_s": 1, "rid": 1}
    monkeypatch.setattr(jarvis_run, "run", claude)
    return s


def test_team_is_sized_after_the_long_searches(scan):
    assert run_task.main("scout") == 0
    first, finish, finish2, packets, packets2, hunt = scan["prompts"]
    assert "Solo mode" in first and "Solo mode" in finish  # 5 fit at the start, 1 by now
    assert "parallel" not in packets and "with 1 agent" in hunt
    log = run_task.MEMORY_LOG.read_text(encoding="utf-8")
    assert "scan: free 0.60 GB, agents 1 of 5" in log


def test_team_stays_whole_when_memory_is_fine(scan):
    scan["after"] = 9
    run_task.main("scout")
    assert "Team mode with 5 agents" in scan["prompts"][0] and "up to 5 at once" in scan["prompts"][3]
    assert "with 5 agent" in scan["prompts"][-1]


def test_auto_mode_may_grow_back(scan, monkeypatch):
    monkeypatch.setenv("JARVIS_AUTO_AGENTS", "1")
    run_task.main("scout")
    assert "Team mode with 5 agents, memory auto mode on" in scan["prompts"][0]
    assert "team.py room 5" in scan["prompts"][3] and "with 1 agent" in scan["prompts"][-1]


def test_second_scan_does_not_start(scan, capsys):
    with lock.hold(run_task.SCAN_LOCK) as mine:
        assert mine
        assert run_task.main("scout") == 3
    assert scan["prompts"] == [] and "already running" in capsys.readouterr().out
    assert run_task.main("scout") == 0  # free again


def test_lock_is_dropped_when_its_program_is_killed(tmp_path):
    f = tmp_path / "x.lock"
    code = (f"import sys,time; sys.path.insert(0, {str(ROOT / 'scripts')!r}); import lock\n"
            f"with lock.hold({str(f)!r}) as m:\n    print(m, flush=True); time.sleep(60)")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "True"
        with lock.hold(f) as mine:
            assert not mine
    finally:
        p.kill()
        p.communicate()
    with lock.hold(f) as mine:
        assert mine


def test_worker_frees_a_queue_stuck_by_a_crash(monkeypatch, tmp_path, scan, capsys):
    monkeypatch.setattr(runlog, "DB", tmp_path / "runs.db")
    monkeypatch.delenv("JARVIS_CHILD", raising=False)
    dead, waiting = taskq.add("one"), taskq.add("two")
    assert taskq._claim() == dead  # the PC dies here
    with lock.hold(taskq.LOCK):  # a live worker's task is never touched
        assert taskq.main(["work"]) == 0
    assert taskq.get(dead)["status"] == "running"
    assert taskq.main(["work"]) == 0
    assert taskq.get(dead)["status"] == "interrupted" and taskq.get(waiting)["status"] == "done"


def test_only_named_scripts_may_run():
    allow = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    rules = [r[5:-1] for r in allow if r.startswith("Bash(")]
    for f in (ROOT / "scripts").glob("*.py"):  # a new script needs its own line
        for py in ("python", "python3"):
            assert f"{py} scripts/{f.name} *" in rules, f.name
    for bad in ("python scripts/../data/evil.py", "python scripts/evil.py x", "python data/evil.py"):
        assert not any(fnmatchcase(bad, r) for r in rules), bad
