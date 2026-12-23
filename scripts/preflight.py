#!/usr/bin/env python3
"""Startup checks. Catches a broken setup before it fails silently at 8am.

  python scripts/preflight.py
  python scripts/preflight.py --snapshot [file]   also write logs/readiness.json: yes/no answers only
Exit code 1 if any FAIL. WARN means it works but you should look.
"""
import importlib.util
import json
import os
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


def trust_problem() -> str:
    """'' when Claude Code trusts this folder, else what to do. Until then it ignores .claude/settings.json, so every
    Jarvis script is refused in an unattended run. Read only: accepting is the user's decision."""
    fix = "Claude Code ignores Jarvis's permissions here. Run `claude` in this folder and pick \"Yes, I trust this folder\" (the default is No)."
    home = os.environ.get("CLAUDE_CONFIG_DIR")
    try:
        projects = json.loads((Path(home or Path.home()) / ".claude.json").read_text(encoding="utf-8"))["projects"]
        mine = [v for k, v in projects.items() if os.path.normcase(k) == os.path.normcase(str(ROOT))]
        return "" if any(v.get("hasTrustDialogAccepted") is True for v in mine) else fix
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return fix


def null_keys(d) -> list:
    """Names of the settings that are still null, nested ones too. Keys starting with _ are notes."""
    out = []
    for k, v in d.items():
        if k.startswith("_"):
            continue
        if v is None:
            out.append(k)
        elif isinstance(v, dict):
            out += null_keys(v)
    return out


def run_checks():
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
    try:
        s = json.loads((ROOT / ".claude" / "settings.json").read_text())
        deny = " ".join(s.get("permissions", {}).get("deny", []))
        ok = all(x in deny for x in ("send_message", "run_code_unsafe", "Read(.env)", "Read(.env.*)", "Read(.browser-profile/**)"))
        r.append(("PASS" if ok else "WARN", "settings.json", "valid, deny rules present" if ok else "valid but deny rules look incomplete"))
    except Exception as e:
        r.append(("FAIL", "settings.json", f"unreadable: {e}"))

    untrusted = trust_problem()
    r.append(("WARN", "folder trust", untrusted) if untrusted else ("PASS", "folder trust", "accepted in Claude Code"))

    tests = [("send blocked", {"tool_name": "mcp__x__send_message"}, 2),
             ("draft allowed", {"tool_name": "mcp__x__create_draft"}, 0),
             ("submit click blocked", {"tool_name": "mcp__playwright__browser_click",
                                       "tool_input": {"element": "Submit application"}}, 2),
             ("JS blocked", {"tool_name": "mcp__playwright__browser_evaluate"}, 2)]
    bad = [n for n, pl, want in tests if _hook(pl) != want]
    r.append(("FAIL" if bad else "PASS", "safety hook", f"failed: {bad}" if bad else "4/4 self-tests pass"))
    import jarvis_run
    problem = jarvis_run.hook_problem()
    r.append(("FAIL" if problem else "PASS", "safety hook command", problem or "starts the way Claude Code starts it"))

    want = {"research", "programming", "cybersecurity", "career", "data-science", "system", "personal-assistant",
            "job-searcher", "job-reader", "packet-builder", "board-hunter", "onboard-researcher"}
    have = {f.stem for f in (ROOT / ".claude" / "agents").glob("*.md")}
    r.append(("PASS", "agents", f"{len(want)} agent files present") if want <= have else
             ("WARN", "agents", f"missing: {sorted(want - have)}"))
    lvl = os.environ.get("JARVIS_MAX_LEVEL", "")
    if lvl not in ("", "1", "2"):
        r.append(("WARN", "permission level", f"JARVIS_MAX_LEVEL={lvl!r} is set in your environment. Unset it. "
                                              "The default ceiling is 2."))

    if not (ROOT / "data").exists():
        r.append(("FAIL", "data folder", "not created yet. Put your resume in my-resume/ and run: jarvis setup"))
    else:
        try:
            t = ROOT / "data" / ".write_test"
            t.write_text("x")
            t.unlink()
            r.append(("PASS", "data folder", "writable"))
        except Exception as e:
            r.append(("FAIL", "data folder", repr(e)))

    try:
        nulls = null_keys(json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8")))
        if nulls:
            r.append(("WARN", "profile.json", f"{len(nulls)} answer{'s' if len(nulls) != 1 else ''} still null "
                                              f"({', '.join(nulls[:5])}{', ...' if len(nulls) > 5 else ''}). "
                                              "Packets will mark those questions OWNER TO ANSWER."))
    except ValueError:
        r.append(("WARN", "profile.json", "unreadable: not valid JSON"))
    except Exception:
        r.append(("WARN", "profile.json", "missing"))
    import field
    left = field.sample_left(ROOT / "data")
    if left:
        r.append(("WARN", "profile.json", f"not yours yet: {'; '.join(left)}"))
    try:
        todo = (ROOT / "data" / "master_resume.md").read_text().count("TODO")
        if todo:
            r.append(("WARN", "master_resume.md", f"{todo} TODO markers left. Tailoring will be thin."))
    except Exception:
        r.append(("WARN", "master_resume.md", "missing"))
    return r


def format_report(results) -> str:
    return "\n".join(f"{lv:4} {name}: {detail}" for lv, name, detail in results)


def _installed(name) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def snapshot(results) -> dict:
    """Readiness as fixed words and yes/no only. The details of a check can hold paths or names, so none are copied."""
    level = {}
    for lv, name, _ in results:  # a name can come up twice: keep the worst
        level[name] = max(level.get(name, "PASS"), lv, key=("PASS", "WARN", "FAIL").index)

    def ok(name):
        return level.get(name) == "PASS"
    worst = max(level.values(), default="FAIL", key=("PASS", "WARN", "FAIL").index)
    return {"status": {"PASS": "ready", "WARN": "needs_attention", "FAIL": "not_ready"}[worst],
            "python_ok": sys.version_info >= (3, 12), "claude_cli_ok": ok("claude CLI"),
            "hook_ok": ok("safety hook") and ok("safety hook command"), "settings_ok": ok("settings.json"),
            "data_dir_present": (ROOT / "data").is_dir(), "data_dir_writable": ok("data folder"),
            "keyring_available": _installed("keyring"), "rapidfuzz_available": _installed("rapidfuzz")}


def write_snapshot(results, path=None):
    p = Path(path) if path else ROOT / "logs" / "readiness.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(snapshot(results), indent=2) + "\n", encoding="utf-8")


def main(argv) -> int:
    if argv and (argv[0] != "--snapshot" or len(argv) > 2):
        print("Usage: python scripts/preflight.py [--snapshot [file]]", file=sys.stderr)
        return 2
    res = run_checks()
    print(format_report(res))
    code = 1 if any(lv == "FAIL" for lv, _, _ in res) else 0
    if argv:
        try:
            write_snapshot(res, argv[1] if len(argv) > 1 else None)
        except OSError as e:
            print(f"Snapshot not written: {type(e).__name__}", file=sys.stderr)
            return 1
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
