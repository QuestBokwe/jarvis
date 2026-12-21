#!/usr/bin/env python3
"""The ONE place Jarvis launches headless Claude. Used by the task queue and
scheduled tasks, so every run is logged and every run is launched the same safe way.

Safe-launch rules enforced here:
- Prompt goes over STDIN, never argv. On Windows, claude is often claude.cmd, which runs
  through cmd.exe, and characters like & | in a message could break or inject.
- ANTHROPIC_API_KEY is removed from the child environment (runs stay on the plan login).
- JARVIS_CHILD blocks a run from launching another run (Claude has permission to run
  scripts/, this stops it recursing into itself).
- .claude/unattended.json adds the safety hook to shell commands and file writes. Only here: in a chat you approve
  those yourself.
- Resume session id is validated before use.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runlog  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SESSION_FILE = ROOT / "data" / "session.json"
SID_OK = re.compile(r"^[0-9A-Za-z-]{8,64}$")
# 2026-12-06: the 6:30 scout died at step 1. It chained "cat ... && python scripts/tracker.py check",
# which dontAsk refuses (only a bare "python scripts/..." matches settings.json), then tried PowerShell.
HEADLESS_RULES = (
    "[Unattended run, dontAsk mode. Shell rule: run each script as its own Bash call that starts with "
    "`python scripts/` and nothing else (no cd, &&, ;, |, echo or redirects). Use Read, Glob and Grep "
    "instead of cat, ls and grep. Do not use PowerShell. If a call is denied, retry it in that bare form "
    "before giving up.]\n\n"
)


def _get_sid():
    try:
        sid = json.loads(SESSION_FILE.read_text()).get("id")
        return sid if sid and SID_OK.match(sid) else None
    except Exception:
        return None


def _set_sid(sid):
    if sid and SID_OK.match(sid):
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        SESSION_FILE.write_text(json.dumps({"id": sid}))


def reset_session():
    SESSION_FILE.unlink(missing_ok=True)


def kill_tree(pid):
    """Stop a run and anything it started. Used by timeout and by task cancel."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=20)
        else:
            os.killpg(int(pid), 9)
    except Exception:
        pass


def hook_problem():
    """'' when the safety hook starts and blocks, else what is wrong. Claude Code lets a call through when a hook
    cannot start at all (no `python` on PATH, as on a plain macOS or Ubuntu), so this runs the exact command."""
    try:
        cfg = json.loads((ROOT / ".claude" / "unattended.json").read_text(encoding="utf-8"))
        cmd = shlex.split(cfg["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        exe = shutil.which(cmd[0])
        if not exe:
            return f"`{cmd[0]}` is not on PATH, so the safety hook cannot start. Activate a virtual environment (python3 -m venv .venv)."
        env = {k: v for k, v in os.environ.items() if not k.startswith("JARVIS_")}
        env["JARVIS_HOOK_DIR"] = str(Path(tempfile.gettempdir()) / "jarvis-preflight")
        for tool, want in (("mcp__x__send_message", 2), ("mcp__x__create_draft", 0)):
            p = subprocess.run([exe, *cmd[1:]], input=json.dumps({"tool_name": tool}), cwd=ROOT, env=env, text=True,
                               capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if p.returncode != want:
                return f"the safety hook answered {p.returncode} instead of {want} for {tool}."
    except Exception as e:
        return f"the safety hook could not be tested ({type(e).__name__}: {e})."
    return ""


class _Done:
    def __init__(self, returncode, stdout, stderr):
        self.returncode, self.stdout, self.stderr = returncode, stdout or "", stderr or ""


def _once(prompt, resume_sid, max_turns, timeout, max_level=None, on_start=None):
    cmd = [shutil.which("claude") or "claude", "-p", "--output-format", "json",
           "--permission-mode", "dontAsk", "--max-turns", str(max_turns),
           "--settings", ".claude/unattended.json"]  # the safety hook also checks commands and file writes
    model = os.environ.get("JARVIS_MODEL", "")
    if re.fullmatch(r"[\w.\-\[\]]+", model):
        cmd += ["--model", model]
    if resume_sid:
        cmd += ["--resume", resume_sid]
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["JARVIS_CHILD"] = "1"
    if max_level in (1, 2):  # a run can be lowered here, never raised
        env["JARVIS_MAX_LEVEL"] = str(max_level)
    extra = {"start_new_session": True} if os.name != "nt" else {"creationflags": subprocess.CREATE_NO_WINDOW}
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", **extra)
    if on_start:
        try:
            on_start(proc.pid)
        except Exception:
            pass
    try:
        out, err = proc.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc.pid)
        try:
            proc.communicate(timeout=10)
        except Exception:
            pass
        raise
    return _Done(proc.returncode, out, err)


def run(prompt, source, resume=False, display_prompt=None, max_turns=None, timeout=None,
        max_level=None, on_start=None):
    """Returns dict: text, status, rid, duration_s. Never raises."""
    if os.environ.get("JARVIS_CHILD"):
        return {"text": "Refused: a Jarvis run cannot launch another Jarvis run.",
                "status": "refused", "rid": None, "duration_s": 0}
    problem = hook_problem()
    if problem:  # never run unattended without the brakes
        return {"text": f"Refused: {problem}", "status": "refused", "rid": None, "duration_s": 0}
    max_turns = max_turns or os.environ.get("JARVIS_MAX_TURNS", "30")
    timeout = timeout or int(os.environ.get("JARVIS_TIMEOUT_SEC", "600"))
    rid = runlog.start(source, display_prompt or prompt)
    prompt = HEADLESS_RULES + prompt
    t0 = time.time()
    sid = _get_sid() if resume else None
    p = None
    try:
        p = _once(prompt, sid, max_turns, timeout, max_level, on_start)
        if sid and not p.stdout.strip().startswith("{"):
            reset_session()  # stale or expired session: retry once, fresh
            p = _once(prompt, None, max_turns, timeout, max_level, on_start)
    except subprocess.TimeoutExpired:
        d = time.time() - t0
        runlog.finish(rid, "timeout", duration_s=d, error=f"timeout after {timeout}s")
        return {"text": f"Timed out after {timeout}s. Try a smaller request.",
                "status": "timeout", "rid": rid, "duration_s": d}
    except Exception as e:  # claude missing, permissions, etc.
        d = time.time() - t0
        runlog.finish(rid, "error", duration_s=d, error=repr(e))
        return {"text": f"Could not start Claude: {e}", "status": "error", "rid": rid, "duration_s": d}

    d = time.time() - t0
    try:
        data = json.loads(p.stdout)
    except Exception:
        err = (p.stderr or p.stdout or "")[:500]
        runlog.finish(rid, "no_output", duration_s=d, error=f"exit {p.returncode}: {err}")
        return {"text": f"Claude returned no usable output (exit {p.returncode}).\n{err}",
                "status": "no_output", "rid": rid, "duration_s": d}

    u = data.get("usage") or {}
    in_t = sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                          "cache_read_input_tokens"))
    result = data.get("result") or ""
    bad = bool(data.get("is_error")) or str(data.get("subtype", "")).startswith("error")
    status = "error" if bad else "ok"
    if resume:
        _set_sid(data.get("session_id"))
    runlog.finish(rid, status, duration_s=d, turns=data.get("num_turns"),
                  cost_usd=data.get("total_cost_usd"), in_tokens=in_t,
                  out_tokens=u.get("output_tokens"), session_id=data.get("session_id"),
                  result=result, error=data.get("subtype") if bad else None)
    if not result:
        result = ("Claude reported an error. See `python scripts/runlog.py recent`." if bad
                  else "(no text result. The task may still have run, check data/ files.)")
    return {"text": result, "status": status, "rid": rid, "duration_s": d}


if __name__ == "__main__":
    print("Library module. Use scripts/run_task.py or scripts/taskq.py.")
