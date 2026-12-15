#!/usr/bin/env python3
"""Which applications work: response rates by source, score band, resume version, job type. Added 2026-12-01.
Descriptive only. Reads the tracker; changes nothing.

  python scripts/funnel.py

Applied = status applied or later, or a date_applied. Reply = assessment, interview, offer, or
rejected (a human decided). Positive = assessment, interview, offer. "confirmed" is an auto
acknowledgment, not a reply. Groups under 5 applications are marked "too few": no conclusions.
"""
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import tracker  # noqa: E402

APPLIED = {"applied", "confirmed", "assessment", "interview", "offer", "rejected", "ghosted", "withdrawn"}
REPLY = {"assessment", "interview", "offer", "rejected"}
POSITIVE = {"assessment", "interview", "offer"}
MIN_N = 5


def applied(r):
    return bool(r.get("date_applied")) or r["status"] in APPLIED - {"rejected"} or (r["status"] == "rejected" and bool(r.get("date_applied")))


def kind(r):
    text = f"{r.get('role', '')} {r.get('notes', '')}".lower()
    return "internship" if ("intern" in text or "co-op" in text) else "job"


def band(r):
    if r.get("score_band"):
        return r["score_band"]
    try:
        s = int(float(r.get("fit_score") or ""))
    except ValueError:
        return "unscored"
    return "strong" if s >= 80 else "potential" if s >= 70 else "stretch" if s >= 55 else "poor"


def table(rows, key):
    g = defaultdict(lambda: [0, 0, 0])
    for r in rows:
        k = key(r) or "(blank)"
        g[k][0] += 1
        g[k][1] += r["status"] in REPLY
        g[k][2] += r["status"] in POSITIVE
    lines = []
    for k, (n, rep, pos) in sorted(g.items(), key=lambda kv: -kv[1][0]):
        note = "  too few" if n < MIN_N else ""
        lines.append(f"  {k}: {n} applied, {rep} replied ({rep / n:.0%}), {pos} positive ({pos / n:.0%}){note}")
    return lines


def report(rows):
    app = [r for r in rows if applied(r)]
    waiting = sum(1 for r in rows if r["status"] in ("prepared", "awaiting_approval"))
    out = [f"Applications: {len(app)} sent, {waiting} packets prepared but not marked applied."]
    if waiting:
        out.append("  Mark the ones you sent: python scripts/tracker.py update <id> status=applied date_applied=YYYY-MM-DD")
    if not app:
        out.append("No applications marked sent yet, so no response rates. Nothing to learn until some are.")
        return "\n".join(out)
    ghost = sum(1 for r in app if r["status"] == "ghosted")
    out.append(f"Ghosted: {ghost}. Still waiting: {sum(1 for r in app if r['status'] in ('applied', 'confirmed'))}.")
    for title, key in (("By source", lambda r: r.get("source")), ("By score band", band),
                       ("By resume version", lambda r: r.get("resume_version")), ("By type", kind)):
        out += [title + ":"] + table(app, key)
    if len(app) < 20:
        out.append(f"Only {len(app)} applications: treat every rate as a hint, not a finding. Revisit the 70 cutoff at 20+.")
    return "\n".join(out)


if __name__ == "__main__":
    print(report(tracker.load()))
