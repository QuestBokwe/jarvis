"""Background runs must not pop console windows (The user, 2026-12-10: "a lot of terminals").

The bridge used DETACHED_PROCESS, so it had no console and every child (claude, hooks, curl)
opened its own window. Rule: no DETACHED_PROCESS, and every subprocess call in the
background scripts passes CREATE_NO_WINDOW.
"""
import re
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
BACKGROUND = ["start_bridge.py", "jarvis_run.py", "run_task.py", "watchlist.py", "liveness.py",
              "github_lists.py"]


def test_bridge_not_detached():
    src = (SCRIPTS / "start_bridge.py").read_text(encoding="utf-8")
    m = re.search(r'kw\["creationflags"\]\s*=\s*([^#\n]+)', src)
    assert m, "start_bridge must set creationflags on Windows"
    flags = eval(m.group(1))  # plain int literals only
    assert not flags & 0x00000008, "DETACHED_PROCESS makes every child open a window"
    assert flags & 0x08000000, "bridge needs CREATE_NO_WINDOW"


def test_background_subprocess_calls_hide_window():
    for name in BACKGROUND:
        src = (SCRIPTS / name).read_text(encoding="utf-8")
        for m in re.finditer(r"subprocess\.(run|Popen)\(", src):
            if name == "start_bridge.py" or "taskkill" in src[m.end():m.end() + 40]:
                continue  # bridge handled above; taskkill runs from a hidden parent
            depth, i = 1, m.end()
            while depth:
                depth += {"(": 1, ")": -1}.get(src[i], 0)
                i += 1
            call = src[m.start():i]
            ok = "CREATE_NO_WINDOW" in call or "**extra" in call
            assert ok, f"{name}: subprocess call without CREATE_NO_WINDOW: {call[:80]}"
    assert 'CREATE_NO_WINDOW' in (SCRIPTS / "jarvis_run.py").read_text(encoding="utf-8")
