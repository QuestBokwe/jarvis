#!/usr/bin/env python3
"""Writes down where the memory goes while a scan runs, every minute, in logs/memory.log (2026-12-18).

Each line: free memory, what Claude and the Jarvis scripts use, and the three biggest programs on the computer.
A scan writes "scan started" and "scan ended", so the next one can tell when the last one was cut off.
Program names and sizes only, and they never leave this computer. Without psutil only free memory is written.

  python scripts/memwatch.py      the last scan in one line
"""
import re
import sys
import threading
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import logrotate  # noqa: E402

LOG = Path(__file__).resolve().parent.parent / "logs" / "memory.log"
EVERY = 60  # seconds
GB = 1024 ** 3


def usage():
    """-> (Claude GB, its processes, other Jarvis GB, [(program, GB)] biggest first), or None without psutil."""
    try:
        import psutil
    except ImportError:
        return None
    claude = count = other = 0
    try:
        mine = {p.pid for p in psutil.Process().children(recursive=True)}
        mine.add(psutil.Process().pid)
    except psutil.Error:
        mine = set()
    programs = Counter()
    for p in psutil.process_iter(["pid", "name", "memory_info"]):
        mem, name = p.info["memory_info"], p.info["name"] or "?"
        if not mem:  # a system process Jarvis may not look at
            continue
        programs[re.sub(r"\.exe$", "", name, flags=re.I)] += mem.rss
        if p.info["pid"] in mine:
            if re.match(r"claude|node", name, re.I):
                claude, count = claude + mem.rss, count + 1
            else:
                other += mem.rss
    return claude / GB, count, other / GB, [(n, b / GB) for n, b in programs.most_common(3)]


def write(text, log=None):
    log = Path(log or LOG)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")
    except OSError:  # a log problem never stops a scan
        pass


class Watch:
    """with Watch(free=..., stage=...) as w:   w.low is the lowest free memory seen, w.summary() says it in words."""

    def __init__(self, free, stage=lambda: "", log=None, every=EVERY, measure=usage):
        self.free, self.stage, self.log, self.every, self.measure = free, stage, log or LOG, every, measure
        self.low = self.peak = None
        self.low_at = self.low_stage = ""
        self.low_top = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def look(self):
        free, use, stage = self.free(), self.measure(), self.stage()
        parts = [stage or "working", f"free {'unknown' if free is None else f'{free:.2f} GB'}"]
        if use:
            claude, count, other, top = use
            self.peak = max(self.peak or 0, claude)
            parts += [f"Claude {claude:.2f} GB in {count}", f"Jarvis scripts {other:.2f} GB",
                      "biggest: " + ", ".join(f"{n} {g:.2f}" for n, g in top)]
        if free is not None and (self.low is None or free < self.low):
            self.low, self.low_at, self.low_stage = free, f"{datetime.now():%H:%M}", stage
            self.low_top = use[3] if use else []
        write(" | ".join(parts), self.log)

    def now(self):
        try:
            self.look()
        except Exception as e:  # measuring must never stop a scan
            write(f"could not measure: {type(e).__name__}", self.log)

    def _loop(self):
        while True:
            self.now()
            if self._stop.wait(self.every):
                return

    def summary(self):
        out = []
        if self.low is not None:
            out.append(f"lowest free memory {self.low:.2f} GB at {self.low_at}" + (f" ({self.low_stage})" if self.low_stage else ""))
        if self.peak is not None:
            out.append(f"Claude used up to {self.peak:.2f} GB")
        if self.low_top:
            out.append("biggest programs then: " + ", ".join(f"{n} {g:.2f} GB" for n, g in self.low_top))
        return "; ".join(out)

    def __enter__(self):
        logrotate.rotate(self.log)
        write("scan started", self.log)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=10)
        write("scan ended" + (f": {self.summary()}" if self.summary() else ""), self.log)


def _lines(log=None):
    try:
        return Path(log or LOG).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def cut_off(log=None):
    """What the last scan's final reading was when it never wrote "scan ended", else ''. Ask before a new one starts."""
    last = ""
    for ln in _lines(log):
        if ln.endswith(" scan started"):
            last = ln
        elif " scan ended" in ln:
            last = ""
        elif last:
            last = ln
    return last


def last_scan(log=None):
    """The last finished scan's summary, or ''."""
    done = [ln for ln in _lines(log) if " scan ended: " in ln]
    return f"Last scan ({done[-1][:16]}): {done[-1].split(' scan ended: ', 1)[1]}." if done else ""


if __name__ == "__main__":
    print(last_scan() or "No finished scan has been measured yet.")
    if cut_off():
        print(f"A scan is running now or was cut off. Last reading: {cut_off()}")
