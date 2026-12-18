#!/usr/bin/env python3
"""Task queue for Jarvis. Lives in data/runs.db next to the run log.

  python scripts/taskq.py add "<prompt>" [--agent NAME] [--timeout SEC] [--level 1|2]
  python scripts/taskq.py list [n]
  python scripts/taskq.py show <id>         full result of a task
  python scripts/taskq.py cancel <id>
  python scripts/taskq.py work [--all]      run the next queued task (or all of them)

Rules:
- One task runs at a time. Order is first in, first out.
- Every task has a timeout (default 600s, max 3600s). A task that runs over is stopped.
- cancel works on a queued task (it never starts) and on a running one (it is stopped).
- A task's level can only be 1 (read only) or 2 (reversible prep). Nothing queued here
  can send, submit, or delete: the hook still blocks those.
- A task cut off by a crash or power cut is marked interrupted the next time the worker starts. It is not
  run again by itself: add it again if you still want it.
- A Jarvis run cannot start the worker (recursion guard), it can only add, list, cancel.
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lock  # noqa: E402
import runlog  # noqa: E402

AGENTS = ("research", "programming", "cybersecurity", "career", "data-science", "system",
          "personal-assistant")
OPEN = ("queued", "running")
LOCK = runlog.ROOT / "logs" / "taskq.lock"
SCHEMA = """CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, source TEXT, prompt TEXT, agent TEXT,
  level INTEGER, timeout_s INTEGER, status TEXT, pid INTEGER, run_id INTEGER,
  started TEXT, finished TEXT, cancel INTEGER DEFAULT 0, result TEXT)"""


def _conn():
    c = runlog._conn()
    c.execute(SCHEMA)
    return c


def add(prompt, source="cli", agent=None, timeout_s=600, level=2):
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("empty prompt")
    if agent and agent not in AGENTS:
        raise ValueError(f"unknown agent '{agent}'. Choose from: {', '.join(AGENTS)}")
    if level not in (1, 2):
        raise ValueError("level must be 1 or 2")
    timeout_s = min(max(int(timeout_s), 30), 3600)
    with _conn() as c:
        return c.execute("INSERT INTO tasks (created, source, prompt, agent, level, timeout_s, status) "
                         "VALUES (?,?,?,?,?,?,'queued')",
                         (runlog._now(), source, prompt[:4000], agent, level, timeout_s)).lastrowid


def get(tid):
    with _conn() as c:
        c.row_factory = __import__("sqlite3").Row
        r = c.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    return dict(r) if r else None


def listing(n=10):
    with _conn() as c:
        rows = c.execute("SELECT id, status, agent, timeout_s, prompt FROM tasks ORDER BY id DESC LIMIT ?",
                         (n,)).fetchall()
    if not rows:
        return "No tasks yet."
    return "\n".join(f"#{i} {st:9} {a or 'jarvis':18} {t}s | {(p or '')[:50]!r}" for i, st, a, t, p in rows)


def cancel(tid):
    """Returns a short message. Queued: never starts. Running: process tree is stopped."""
    t = get(tid)
    if not t:
        return f"No task #{tid}."
    if t["status"] == "queued":
        with _conn() as c:
            n = c.execute("UPDATE tasks SET status='cancelled', cancel=1, finished=? "
                          "WHERE id=? AND status='queued'", (runlog._now(), tid)).rowcount
        if n:
            return f"Task #{tid} cancelled before it started."
        t = get(tid)
    if t["status"] == "running":
        with _conn() as c:
            c.execute("UPDATE tasks SET cancel=1 WHERE id=?", (tid,))
        if t["pid"]:
            import jarvis_run
            jarvis_run.kill_tree(t["pid"])
        return f"Task #{tid} is being stopped."
    return f"Task #{tid} already finished ({t['status']})."


def _claim():
    """Atomically take the oldest queued task. None if the queue is empty or one is running."""
    c = _conn()
    try:
        c.isolation_level = None
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM tasks WHERE status='running'").fetchone():
            c.execute("COMMIT")
            return None
        r = c.execute("SELECT id FROM tasks WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if r:
            c.execute("UPDATE tasks SET status='running', started=? WHERE id=?", (runlog._now(), r[0]))
        c.execute("COMMIT")
        return r[0] if r else None
    finally:
        c.close()


def mark_stale():
    """Tasks left 'running' by a crash or restart. Only call while holding LOCK: then no other worker is alive."""
    with _conn() as c:
        return c.execute("UPDATE tasks SET status='interrupted', finished=? WHERE status='running'",
                         (runlog._now(),)).rowcount


def work_one(runner=None):
    """Run the next queued task. Returns the finished task dict, or None if nothing ran."""
    if os.environ.get("JARVIS_CHILD"):
        return None
    tid = _claim()
    if tid is None:
        return None
    t = get(tid)
    if runner is None:
        import jarvis_run
        runner = jarvis_run.run
    prompt = t["prompt"]
    if t["agent"]:
        prompt = f"Use the {t['agent']} agent for this task.\n\n{prompt}"

    def on_start(pid):
        with _conn() as c:
            c.execute("UPDATE tasks SET pid=? WHERE id=?", (pid, tid))

    try:
        res = runner(prompt, f"task:{tid}", display_prompt=t["prompt"], timeout=t["timeout_s"],
                     max_level=t["level"], on_start=on_start)
    except Exception as e:  # the runner promises not to raise, but a task must never stay 'running'
        res = {"status": "error", "text": repr(e), "rid": None}
    cancelled = (get(tid) or {}).get("cancel")
    status = "cancelled" if cancelled else {"ok": "done", "timeout": "timeout"}.get(res["status"], "failed")
    with _conn() as c:
        c.execute("UPDATE tasks SET status=?, finished=?, run_id=?, result=?, pid=NULL WHERE id=?",
                  (status, runlog._now(), res.get("rid"), (res.get("text") or "")[:4000], tid))
    return get(tid)


def _work(every):
    ran = 0
    while True:
        t = work_one()
        if not t:
            break
        ran += 1
        print(f"#{t['id']} {t['status']}: {(t['result'] or '')[:200]}")
        import notify
        notify.send(f"Task #{t['id']} {t['status']}.\n{t['result'] or ''}")
        if not every:
            break
    if not ran:
        print("Nothing to run (queue empty).")


def _opt(args, name, default):
    if name in args:
        i = args.index(name)
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return default


def main(a):
    try:
        if a[:1] == ["add"]:
            rest = a[1:]
            agent = _opt(rest, "--agent", None)
            timeout = int(_opt(rest, "--timeout", 600))
            level = int(_opt(rest, "--level", 2))
            tid = add(" ".join(rest), "cli", agent, timeout, level)
            print(f"Task #{tid} queued.")
        elif a[:1] == ["list"]:
            print(listing(int(a[1]) if len(a) > 1 else 10))
        elif a[:1] == ["show"] and len(a) > 1 and re.fullmatch(r"\d+", a[1]):
            t = get(int(a[1]))
            print(f"#{t['id']} {t['status']} agent={t['agent'] or 'jarvis'}\n\n{t['result'] or '(no result)'}"
                  if t else f"No task #{a[1]}.")
        elif a[:1] == ["cancel"] and len(a) > 1 and re.fullmatch(r"\d+", a[1]):
            print(cancel(int(a[1])))
        elif a[:1] == ["work"]:
            if os.environ.get("JARVIS_CHILD"):
                print("Refused: a Jarvis run cannot start the task worker.")
                return 1
            with lock.hold(LOCK) as mine:
                if not mine:
                    print("Nothing started: another task worker is already running.")
                    return 0
                n = mark_stale()
                runlog.mark_stale("task:")  # the same runs in the run log
                if n:
                    print(f"{n} task(s) cut off by a crash or restart: marked interrupted.")
                _work("--all" in a)
        else:
            print(__doc__)
            return 1
    except (ValueError, IndexError) as e:
        print(f"Error: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
