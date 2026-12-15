#!/usr/bin/env python3
"""Fail-closed wrapper for block_unsafe.py (added 2026-12-01).

Claude Code treats any hook exit code other than 2 as "allow". So if block_unsafe.py
has a syntax error or crashes, every safety rule silently turns off. This launcher
loads it and turns ANY error (import, syntax, indentation, runtime) into exit 2: block.
Keep this file tiny so it is hard to break. settings.json points here.
"""
import importlib.util
import sys
from pathlib import Path


def run():
    try:
        spec = importlib.util.spec_from_file_location("block_unsafe", Path(__file__).with_name("block_unsafe.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        code = mod.main()
        return code if code in (0, 2) else 2
    except SystemExit as e:
        return e.code if e.code in (0, 2) else 2
    except BaseException as e:  # noqa: BLE001 (any failure must block)
        print(f"Blocked by Jarvis: safety hook failed ({type(e).__name__}: {e}). Failing closed. "
              "Fix .claude/hooks/block_unsafe.py.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run())
