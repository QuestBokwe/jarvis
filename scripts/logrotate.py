#!/usr/bin/env python3
"""Keep a log file from growing forever. logs/bridge.log had reached 19.5 MB (2026-12-14).

rotate("x.log") when it is over max_bytes: x.log -> x.log.1 -> x.log.2, the oldest is dropped.
Never raises: a log problem must not stop the hook or the bridge.
"""
from pathlib import Path

MAX_BYTES = 2_000_000
KEEP = 2


def rotate(path, max_bytes=MAX_BYTES, keep=KEEP):
    """-> True when the file was rotated."""
    path = Path(path)
    try:
        if not path.exists() or path.stat().st_size <= max_bytes:
            return False
        for i in range(keep, 0, -1):
            src = path if i == 1 else path.with_name(f"{path.name}.{i - 1}")
            if src.exists():
                src.replace(path.with_name(f"{path.name}.{i}"))
        return True
    except OSError:  # another program has it open: try again next time
        return False
