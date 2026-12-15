#!/usr/bin/env python3
"""Start the Telegram bridge in the background if it is not already running.

  python scripts/start_bridge.py          start it (does nothing if it is already up)
  python scripts/start_bridge.py status
  python scripts/start_bridge.py stop

Runs from the SessionStart hook in .claude/settings.json, so opening `claude` in this
folder brings the bridge up. Safe to call any number of times: only one bridge runs.
It never starts from inside a Jarvis run (JARVIS_CHILD), and it never prints the token.
Log: logs/bridge.log, kept small by the bridge itself. Crashes before it can log: logs/bridge.out.log.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PID = ROOT / "logs" / "bridge.pid"
LOG = ROOT / "logs" / "bridge.out.log"  # raw output; telegram_bot.py writes logs/bridge.log


def _win_exe(pid):
    """Program path of a live Windows process in lower case, or ''. Asks Windows directly: the old
    `tasklist` call timed out now and then, and a live bridge looked dead (2026-12-14)."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                            ctypes.POINTER(wintypes.DWORD))
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k.OpenProcess(0x1000 | 0x00100000, False, pid)  # limited query + synchronize
    if not h:
        return ""
    try:
        if k.WaitForSingleObject(h, 0) == 0:  # it has already exited
            return ""
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return buf.value.lower() if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k.CloseHandle(h)


def alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        return "python" in _win_exe(pid)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def running_pid():
    """PID of the live bridge, or None. A stale pid file counts as not running."""
    try:
        pid = int(PID.read_text().strip())
    except Exception:
        return None
    return pid if alive(pid) else None


def claim():
    """Called by the bridge itself at startup. False means another bridge is already up."""
    other = running_pid()
    if other and other != os.getpid():
        return False
    PID.parent.mkdir(parents=True, exist_ok=True)
    PID.write_text(str(os.getpid()))
    return True


def env_ready():
    vals = {}
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"')
    except Exception:
        return False
    return bool(vals.get("TELEGRAM_BOT_TOKEN")) and vals.get("TELEGRAM_USER_ID", "").isdigit()


def start():
    if os.environ.get("JARVIS_CHILD"):
        return ""  # a headless Jarvis run: stay silent, start nothing
    if running_pid():
        return "Telegram bridge: already running."
    if not env_ready():
        return ("Telegram bridge: not started. Fill TELEGRAM_BOT_TOKEN and TELEGRAM_USER_ID "
                "(your positive numeric id) in .env.")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import logrotate
    logrotate.rotate(LOG)
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x00000200 | 0x08000000  # new group + hidden console; children inherit it instead of each opening a window (2026-12-10)
    else:
        kw["start_new_session"] = True
    try:
        with LOG.open("a", encoding="utf-8") as f:
            subprocess.Popen([sys.executable, str(ROOT / "bridge" / "telegram_bot.py")], cwd=ROOT, env=env,
                             stdin=subprocess.DEVNULL, stdout=f, stderr=f, close_fds=True, **kw)
    except Exception as e:
        return f"Telegram bridge: could not start ({type(e).__name__}). See logs/bridge.out.log."
    return "Telegram bridge: started in the background. Log: logs/bridge.log."


def stop():
    pid = running_pid()
    if not pid:
        return "Telegram bridge: not running."
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20)
    else:
        os.kill(pid, 15)
    return f"Telegram bridge: stopped (pid {pid})."


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "start"
    try:
        if cmd == "status":
            p = running_pid()
            msg = f"Telegram bridge: running (pid {p})." if p else "Telegram bridge: not running."
        elif cmd == "stop":
            msg = stop()
        else:
            msg = start()
    except Exception as e:  # a hook must never break the session
        msg = f"Telegram bridge: check failed ({type(e).__name__})."
    if msg:
        print(msg)
    sys.exit(0)
