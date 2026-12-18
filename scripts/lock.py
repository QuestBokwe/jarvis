#!/usr/bin/env python3
"""One-at-a-time locks for long jobs. The operating system drops the lock when the program ends, even after a
crash or power cut, so a lock can never be left behind (a saved pid could be).

  with lock.hold(path) as mine:
      if not mine: ...another copy is running
"""
import sys
import time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def hold(path, wait=0):
    """Yields True when this program now holds the lock, False when another one still does after `wait` seconds."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as f:
        end = time.monotonic() + wait
        while True:
            f.seek(0)
            try:
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    yield False
                    return
                time.sleep(0.1)
        try:
            yield True
        finally:  # closing the file would release it too, but on Windows maybe not at once
            if sys.platform == "win32":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
