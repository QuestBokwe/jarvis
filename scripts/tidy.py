#!/usr/bin/env python3
"""Weekly cleanup. Added 2026-12-14. Runs after the weekly backup.

  python scripts/tidy.py          do it
  python scripts/tidy.py --dry    only say what would happen

- .playwright-mcp/: keeps the 10 newest browser snapshots, deletes the rest (they are throwaway).
- data/: raw scan files older than 14 days MOVE to data/archive/. Nothing in data/ is ever deleted.
- logs/: rotates big logs.
"""
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import logrotate  # noqa: E402

KEEP_SNAPSHOTS = 10
KEEP_DAYS = 14
# Machine-made scan files only. Reports the user reads (scout-DATE.md) move too once they are old.
RAW = re.compile(r"^(scout_rows-|scout-\d{4}|backfill-|triage-\d{4}|followups-\d{4})")


def tidy(root=ROOT, dry=False, now=None):
    """-> list of sentences."""
    now, out = now or time.time(), []
    snaps = root / ".playwright-mcp"
    if snaps.is_dir():
        files = sorted((f for f in snaps.iterdir() if f.is_file()), key=lambda f: -f.stat().st_mtime)
        # The safety hook reads the newest page-*.yml, so those ten are counted on their own.
        pages = [f for f in files if f.name.startswith("page-")][:KEEP_SNAPSHOTS]
        old = [f for f in files if f not in pages and f not in files[:KEEP_SNAPSHOTS]]
        for f in old:
            if not dry:
                f.unlink(missing_ok=True)
        out.append(f"{len(old)} old browser snapshots deleted")
    data, n = root / "data", 0
    for base in (data, data / "scout_runs"):
        for f in sorted(base.iterdir()) if base.is_dir() else []:
            if f.is_file() and (base.name == "scout_runs" or RAW.match(f.name)) and now - f.stat().st_mtime > KEEP_DAYS * 86400:
                dest = data / "archive" / f.relative_to(data)
                if dest.exists():
                    continue
                n += 1
                if not dry:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(dest))
    out.append(f"{n} old scan files moved to data/archive/")
    for name in ("bridge.out.log", "tool_calls.log"):
        if not dry and logrotate.rotate(root / "logs" / name):
            out.append(f"rotated {name}")
    return out


if __name__ == "__main__":
    print("\n".join(tidy(dry="--dry" in sys.argv)))
