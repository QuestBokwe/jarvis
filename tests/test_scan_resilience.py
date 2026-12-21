"""A cut-off scan picks up where it stopped, memory is tracked, scheduled runs speak up, the brief waits, and
unattended runs may only use Jarvis scripts and data/ (2026-12-18)."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import lock  # noqa: E402
import memwatch  # noqa: E402
import notify  # noqa: E402
import run_task  # noqa: E402
import source_health  # noqa: E402
from test_memory_and_locks import scan  # noqa: E402,F401


# ---------- resume ----------
@pytest.fixture
def searches(monkeypatch):
    s = SimpleNamespace(ran=[], code=0, down=False)

    def run(cmd, **k):
        s.ran.append(Path(cmd[1]).name)
        source_health.record([{"source": "board:lever", "name": f"down {s.down}", "count": 0, "error": "timeout" if s.down else ""}])
        return SimpleNamespace(returncode=s.code, stdout="ok", stderr="")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(run_task, "PREFETCH", (("one", ["one.py"], 9), ("two", ["two.py"], 9)))
    return s


def test_finished_searches_are_not_repeated_today(searches):
    assert run_task.prefetch() == [] and searches.ran == ["one.py", "two.py"]
    run_task.prefetch()
    assert len(searches.ran) == 2
    p = json.loads(run_task.PROGRESS.read_text()) | {"date": "2026-01-01"}  # yesterday's progress is worth nothing
    run_task.PROGRESS.write_text(json.dumps(p))
    run_task.prefetch()
    assert len(searches.ran) == 4


def test_failed_or_empty_handed_searches_run_again(searches):
    searches.code = 1
    assert run_task.prefetch() == ["one", "two"] and run_task.progress() == []
    searches.code, searches.down = 0, True
    run_task.prefetch()
    assert run_task.progress() == []
    run_task.PROGRESS.write_text("broken")
    assert run_task.progress() == []


def test_progress_is_kept_after_a_failed_scan_and_cleared_after_a_good_one(scan, monkeypatch):  # noqa: F811
    run_task.finished("workday")
    good = run_task.jarvis_run.run
    monkeypatch.setattr(run_task.jarvis_run, "run", lambda *a, **k: {"status": "no_output", "text": "died", "duration_s": 1, "rid": 1})
    sent = []
    monkeypatch.setattr(notify, "send", lambda t, *a: sent.append(t))
    assert run_task.main("scout") == 1 and run_task.progress() == ["workday"]
    assert "lowest free memory" in sent[-1]  # the failure notice says what memory did
    monkeypatch.setattr(run_task.jarvis_run, "run", good)
    assert run_task.main("scout") == 0 and run_task.progress() == []
    assert "An earlier scan today was cut off" in scan["prompts"][0]
    run_task.main("scout")
    assert "cut off" not in scan["prompts"][-6]


# ---------- memory ----------
def test_watch_names_what_used_the_memory(tmp_path):
    log, free = tmp_path / "m.log", iter([3.0, 0.4] + [2.0] * 99)
    use = lambda: (0.8, 2, 0.1, [("chrome", 2.2), ("claude", 0.8)])  # noqa: E731
    with memwatch.Watch(lambda: next(free), lambda: "reading", log, every=0.02, measure=use) as w:
        assert memwatch.cut_off(log)  # running, so not ended yet
        time.sleep(0.3)
    assert w.low == 0.4 and "0.40 GB" in w.summary() and "(reading)" in w.summary() and "chrome 2.20 GB" in w.summary()
    assert memwatch.cut_off(log) == "" and "0.40 GB" in memwatch.last_scan(log)


def test_measuring_never_stops_a_scan(tmp_path):
    with memwatch.Watch(lambda: 1 / 0, log=tmp_path / "m.log", every=0.02):
        time.sleep(0.1)
    assert "could not measure: ZeroDivisionError" in (tmp_path / "m.log").read_text()


def test_real_measurement():
    claude, count, other, top = memwatch.usage()
    assert other > 0 and top and top[0][1] > 0


def test_next_scan_reports_the_one_that_was_cut_off(scan, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(notify, "send", lambda t, *a: sent.append(t))
    memwatch.write("scan started", run_task.MEMORY_LOG)
    memwatch.write("Claude is scoring jobs | free 0.11 GB", run_task.MEMORY_LOG)  # then the PC dies
    run_task.main("scout")
    assert "cut off" in sent[0] and "free 0.11 GB" in sent[0]


# ---------- scheduled runs ----------
def test_scheduled_refusal_reaches_the_news(scan, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(notify, "send", lambda t, *a: sent.append(t))
    monkeypatch.setattr(sys, "stdin", None)  # what a Windows scheduled task has
    with lock.hold(run_task.SCAN_LOCK):
        assert run_task.main("scout") == 3
    assert "already running" in sent[0]


def test_scheduled_find_without_a_window(tmp_path):
    """The real thing: pythonw.exe on Windows, the way `jarvis schedule` sets it up."""
    for d in ("scripts", "examples/data"):
        (tmp_path / d).mkdir(parents=True)
    for f in [ROOT / "jarvis_cli.py", *(ROOT / "scripts").glob("*.py"), ROOT / "examples" / "data" / "profile.json"]:
        (tmp_path / f.relative_to(ROOT)).write_bytes(f.read_bytes())
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.json").write_bytes((ROOT / "examples" / "data" / "profile.json").read_bytes())
    cli = str(tmp_path / "jarvis_cli.py")
    env = {k: v for k, v in os.environ.items() if not k.startswith("JARVIS_")}
    if sys.platform == "win32":
        exe = Path(sys.executable).with_name("pythonw.exe")
        if not exe.exists():
            pytest.skip("no pythonw.exe")
        cmd, extra = [str(exe), cli, "find"], {"creationflags": subprocess.DETACHED_PROCESS}
    else:
        code = f"import runpy,sys; sys.stdin=sys.stdout=sys.stderr=None; sys.argv=['x','find']; runpy.run_path({cli!r}, run_name='__main__')"
        cmd, extra = [sys.executable, "-c", code], {}
    assert subprocess.run(cmd, env=env, timeout=60, **extra).returncode == 1
    assert "jarvis find did not start" in (tmp_path / "data" / "notifications.md").read_text(encoding="utf-8")


def test_ask_agents_survives_no_input(monkeypatch):
    sys.path.insert(0, str(ROOT))
    import jarvis_cli
    monkeypatch.setattr(sys, "stdin", None)
    monkeypatch.delenv("JARVIS_AGENTS", raising=False)
    monkeypatch.setattr(run_task, "agents", lambda: 2)
    assert jarvis_cli.ask_agents(run_task, ask=lambda _: 1 / 0) == 2


# ---------- brief and scan ----------
def test_brief_waits_for_the_scan_when_memory_is_short(monkeypatch):
    free, naps = [1.0], []
    running = iter([True, True, True, False])
    monkeypatch.setattr(run_task, "scan_running", lambda: next(running))
    monkeypatch.setattr(run_task, "free_memory_gb", lambda: free[0])
    assert run_task.wait_for_scan("brief", sleep=naps.append) and len(naps) == 3
    monkeypatch.setattr(run_task, "scan_running", lambda: True)
    free[0] = 6.0  # plenty: both may run
    assert run_task.wait_for_scan("brief", sleep=lambda s: 1 / 0)
    free[0], sent = 1.0, []
    monkeypatch.setattr(notify, "tell", sent.append)
    assert not run_task.wait_for_scan("brief", sleep=lambda s: None) and "did not run" in sent[0]


def test_a_look_at_the_lock_never_turns_a_scan_away(tmp_path):
    f = tmp_path / "l"
    code = (f"import sys,time; sys.path.insert(0, {str(ROOT / 'scripts')!r}); import lock\n"
            f"with lock.hold({str(f)!r}) as m:\n    print(m, flush=True); time.sleep(.5)")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    p.stdout.readline()
    with lock.hold(f, wait=10) as mine:
        assert mine
    p.communicate()


# ---------- safety hook in unattended runs ----------
def hook(tool, inp, agent=None, child="1", tmp=None, **env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("JARVIS_")} | {"JARVIS_HOOK_DIR": str(tmp)} | env
    if child:
        e["JARVIS_CHILD"] = child
    body = {"tool_name": tool, "tool_input": inp} | ({"agent_type": agent} if agent else {})
    return subprocess.run([sys.executable, str(ROOT / ".claude/hooks/hook_launcher.py")], input=json.dumps(body), env=e,
                          capture_output=True, text=True, cwd=ROOT).returncode


@pytest.mark.parametrize("cmd,ok", [
    ("python scripts/tracker.py list", True), ("python3 scripts/field.py", True), ("python jarvis_cli.py today", True),
    ("""python scripts/rejects.py add '{"company":"A&B; C | D > E"}' "fee" "Pay $50 (once) & start" """, True),
    ("""python scripts/job_score.py '{"title":"O'\\''Neil `x` $(y)"}'""", True),
    ('python scripts/tracker.py add "{\\"company\\":\\"A & B\\"}"', True),
    ("python scripts/tracker.py list; cat .env", False), ("python scripts/tracker.py list && ls", False),
    ("python scripts/tracker.py list\ncat .env", False), ("python scripts/tracker.py list > x", False),
    ('python scripts/tracker.py show "$(cat .env)"', False), ("python scripts/tracker.py show `cat .env`", False),
    ("python scripts/../data/evil.py", False), ("python data/evil.py", False), ("python -c 'x'", False),
    ("cat .env", False), ("ls", False), ("cd / && python scripts/x.py", False), ("", False),
    ("python scripts/tracker.py show 'x", False)])
def test_unattended_commands(cmd, ok, tmp_path):
    assert hook("Bash", {"command": cmd}, tmp=tmp_path) == (0 if ok else 2)


@pytest.mark.parametrize("path,ok", [
    ("data/scout-2026-12-18.md", True), ("data/applications/jobs/x/resume.md", True), ("data/memory/projects.md", True),
    ("scripts/tracker.py", False), (".claude/settings.json", False), ("data/../scripts/tracker.py", False), (".env", False),
    ("data/master_resume.md", False), ("data/Profile.json", False), ("data/tracker.db", False), ("data/x.py", False),
    ("../outside.txt", False), ("", False)])
def test_unattended_writes(path, ok, tmp_path):
    for p in (path, str(ROOT / path)) if path else (path,):
        assert hook("Write", {"file_path": p, "content": "x"}, tmp=tmp_path) == (0 if ok else 2), p


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file names")
def test_other_spellings_of_a_kept_file_are_refused(tmp_path):
    kept = ROOT / "data" / "master_resume.md"
    assert kept.exists()
    names = [f"{kept}.", f"{kept} ", f"{kept}::$DATA"]
    import ctypes
    buf = ctypes.create_unicode_buffer(500)
    if ctypes.windll.kernel32.GetShortPathNameW(str(kept), buf, 500):
        names.append(buf.value)  # MASTER~1.MD, where the disk keeps short names
    for p in names:
        assert hook("Write", {"file_path": p, "content": "x"}, tmp=tmp_path) == 2, p


def test_hook_limits_each_job_agent(tmp_path):
    run = lambda a, s: hook("Bash", {"command": f"python scripts/{s}"}, a, tmp=tmp_path)  # noqa: E731
    write = lambda a, p: hook("Write", {"file_path": p}, a, tmp=tmp_path)  # noqa: E731
    assert run("job-reader", "job_score.py '{}'") == 0 and run("job-reader", "backup.py") == 2
    assert run("job-searcher", "team.py board") == 0 and run("job-searcher", "tracker.py list") == 2
    assert write("job-reader", "data/x.md") == 2 and write("board-hunter", "data/scout_runs/a.txt") == 0
    assert write("packet-builder", "data/applications/jobs/a/resume.md") == 0 and write("packet-builder", "data/tone.md") == 2
    assert hook("Write", {"file_path": "data/x.md"}, tmp=tmp_path, JARVIS_MAX_LEVEL="1") == 2


def test_chats_are_not_affected(tmp_path):
    assert hook("Bash", {"command": "git status && ls"}, child="", tmp=tmp_path) == 0
    assert hook("Write", {"file_path": "scripts/tracker.py"}, child="", tmp=tmp_path) == 0
    matchers = [g["matcher"] for g in json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PreToolUse"]]
    assert matchers == ["mcp__.*"]


def test_agent_files_match_the_hook_and_the_briefs():
    sys.path.insert(0, str(ROOT / ".claude" / "hooks"))
    import block_unsafe
    briefs = {"job-searcher": "team-scan/brief.md", "job-reader": "job-scout/reader-brief.md", "packet-builder": "team-scan/packet-brief.md"}
    for agent, (scripts, folder) in block_unsafe.JOB_AGENTS.items():
        text = (ROOT / ".claude/agents" / f"{agent}.md").read_text(encoding="utf-8")
        tools = re.search(r"^tools: (.*)$", text, re.M)[1].split(", ")
        assert "mcp__" not in text and "Agent" not in tools and ("Write" in tools) == bool(folder), agent
        for s in scripts:
            assert s in text and (ROOT / "scripts" / s).exists(), s
        if agent in briefs:  # every script its brief asks for must be allowed
            asked = set(re.findall(r"scripts/([a-z_]+\.py)", (ROOT / ".claude/skills" / briefs[agent]).read_text(encoding="utf-8")))
            assert asked <= scripts, (agent, asked - scripts)
    reader = (ROOT / ".claude/agents/job-reader.md").read_text(encoding="utf-8")
    assert "\nmodel: opus\n" in reader  # the user 2026-12-18: accuracy first, its facts decide the score
    assert "unattended.json" in (ROOT / "scripts/jarvis_run.py").read_text(encoding="utf-8")


def test_scout_instructions_stay_short_and_name_real_scripts():
    text = (ROOT / ".claude/skills/job-scout/SKILL.md").read_text(encoding="utf-8")
    assert len(text) < 9500 and not re.search(r"20\d\d-\d\d-\d\d", text)  # history belongs in git
    for s in set(re.findall(r"([a-z_]+\.py)", text)):
        assert (ROOT / "scripts" / s).exists(), s
    labels = re.findall(r"\*\*(\d[a-z])[,.]", text)
    assert len(labels) == len(set(labels))
    for agent in ("job-searcher", "job-reader", "packet-builder"):
        assert f"subagent_type {agent}" in text
