#!/usr/bin/env python3
"""Startup checks. Catches a broken setup before it fails silently at 8am.

  python scripts/preflight.py [--bridge]
Exit code 1 if any FAIL. WARN means it works but you should look.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "block_unsafe.py"


def _hook(payload: dict) -> int:
    try:
        return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), cwd=ROOT,
                              capture_output=True, text=True, timeout=15,
                              env={**os.environ, "JARVIS_ALLOW_SUBMIT": "", "JARVIS_HOOK_DIR": tempfile.gettempdir() + "/jarvis-preflight"}).returncode
    except Exception:
        return -1


def _env_file() -> dict:
    out = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
    return out


def run_checks(bridge: bool = False):
    r = []  # (level, name, detail)

    claude = shutil.which("claude")
    if not claude:
        r.append(("FAIL", "claude CLI", "not on PATH. Install Claude Code and open a new terminal."))
    else:
        try:
            v = subprocess.run([claude, "--version"], capture_output=True, text=True, timeout=30)
            r.append(("PASS" if v.returncode == 0 else "FAIL", "claude CLI", (v.stdout or v.stderr).strip()[:60]))
        except Exception as e:
            r.append(("FAIL", "claude CLI", repr(e)))

    if os.environ.get("ANTHROPIC_API_KEY"):
        r.append(("WARN", "API key", "ANTHROPIC_API_KEY is set in your environment. Jarvis strips it from runs, "
                                    "but interactive claude would bill the API. Unset it."))
    else:
        r.append(("PASS", "API key", "not set, runs use your plan login"))

    env = _env_file()
    if "ANTHROPIC_API_KEY" in env:
        r.append(("FAIL", ".env", "contains ANTHROPIC_API_KEY. Remove it."))
    if bridge:
        missing = [k for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_USER_ID") if not env.get(k)]
        r.append(("FAIL" if missing else "PASS", ".env", f"missing {missing}" if missing else "Telegram values present"))
        try:
            import telegram  # noqa: F401
            r.append(("PASS", "python-telegram-bot", "installed"))
        except ImportError:
            r.append(("FAIL", "python-telegram-bot", "run: pip install -r bridge/requirements.txt"))

    try:
        s = json.loads((ROOT / ".claude" / "settings.json").read_text())
        deny = " ".join(s.get("permissions", {}).get("deny", []))
        ok = "send_message" in deny and "run_code_unsafe" in deny
        r.append(("PASS" if ok else "WARN", "settings.json", "valid, deny rules present" if ok else "valid but deny rules look incomplete"))
    except Exception as e:
        r.append(("FAIL", "settings.json", f"unreadable: {e}"))

    tests = [("send blocked", {"tool_name": "mcp__x__send_message"}, 2),
             ("draft allowed", {"tool_name": "mcp__x__create_draft"}, 0),
             ("submit click blocked", {"tool_name": "mcp__playwright__browser_click",
                                       "tool_input": {"element": "Submit application"}}, 2),
             ("JS blocked", {"tool_name": "mcp__playwright__browser_evaluate"}, 2)]
    bad = [n for n, pl, want in tests if _hook(pl) != want]
    r.append(("FAIL" if bad else "PASS", "safety hook", f"failed: {bad}" if bad else "4/4 self-tests pass"))

    want = {"research", "programming", "cybersecurity", "career", "data-science", "system", "personal-assistant"}
    have = {f.stem for f in (ROOT / ".claude" / "agents").glob("*.md")}
    r.append(("PASS", "agents", "7 agent files present") if want <= have else
             ("WARN", "agents", f"missing: {sorted(want - have)}"))
    lvl = os.environ.get("JARVIS_MAX_LEVEL", "")
    if lvl not in ("", "1", "2"):
        r.append(("WARN", "permission level", f"JARVIS_MAX_LEVEL={lvl!r} is set in your environment. Unset it. "
                                              "The default ceiling is 2."))

    try:
        t = ROOT / "data" / ".write_test"
        t.write_text("x")
        t.unlink()
        r.append(("PASS", "data folder", "writable"))
    except Exception as e:
        r.append(("FAIL", "data folder", repr(e)))

    try:
        prof = (ROOT / "data" / "profile.json").read_text()
        nulls = len(re.findall(r'": null', prof))
        if nulls:
            r.append(("WARN", "profile.json", f"{nulls} answers still null. apply-assist will halt on them."))
    except Exception:
        r.append(("WARN", "profile.json", "missing"))
    try:
        todo = (ROOT / "data" / "master_resume.md").read_text().count("TODO")
        if todo:
            r.append(("WARN", "master_resume.md", f"{todo} TODO markers left. Tailoring will be thin."))
    except Exception:
        r.append(("WARN", "master_resume.md", "missing"))
    return r


def format_report(results) -> str:
    return "\n".join(f"{lv:4} {name}: {detail}" for lv, name, detail in results)


if __name__ == "__main__":
    res = run_checks(bridge="--bridge" in sys.argv)
    print(format_report(res))
    sys.exit(1 if any(lv == "FAIL" for lv, _, _ in res) else 0)
