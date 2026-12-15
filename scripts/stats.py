#!/usr/bin/env python3
"""Trading stats from data/trading/journal.csv. Descriptive only, no predictions.

  python scripts/stats.py [week|all]   (default all)
"""
import csv
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "data" / "trading" / "journal.csv"


MIN_N = 10  # fewer trades than this on either side proves nothing


def broken(row):
    """Names of the rules broken in one trade. 'none', 'no' and '-' mean none."""
    items = [x.strip().lower() for x in re.split(r"[;,|]", row.get("rules_broken") or "")]
    return [x for x in items if x and x not in ("none", "no", "-", "n/a", "0")]


def _r(row):
    try:
        return float(row["r_multiple"])
    except (ValueError, TypeError, KeyError):
        return None


def rule_report(rows):
    """Trades that followed every rule next to trades that broke one. Describes the past, predicts nothing."""
    out, sides = [], {"rules followed": [], "rules broken": []}
    for r in rows:
        sides["rules broken" if broken(r) else "rules followed"].append(_r(r))
    for name, all_rs in sides.items():
        rs = [x for x in all_rs if x is not None]
        if rs:
            few = "  (too few to judge)" if len(rs) < MIN_N else ""
            out.append(f"{name}: {len(rs)} trades, win rate {sum(x > 0 for x in rs) / len(rs):.0%}, "
                       f"avg {sum(rs) / len(rs):+.2f}R{few}")
    counts, cost = Counter(b for r in rows for b in broken(r)), Counter()
    for r in rows:
        for b in broken(r):
            cost[b] += _r(r) or 0
    if counts:
        out.append("most broken rules:")
        out += [f"  {k}: {n} times, {cost[k]:+.1f}R in those trades" for k, n in counts.most_common(3)]
    return out


def main(scope="all"):
    rows = list(csv.DictReader(FILE.open(encoding="utf-8"))) if FILE.exists() else []
    if scope == "week":
        cutoff = (date.today() - timedelta(days=7)).isoformat()
        rows = [r for r in rows if r["date"] >= cutoff]
    if not rows:
        print("No trades logged" + (" this week." if scope == "week" else "."))
        return
    rs, pnl, breaks, wins = [], 0.0, 0, 0
    for r in rows:
        try:
            rm = float(r["r_multiple"])
            rs.append(rm)
            wins += rm > 0
        except ValueError:
            pass
        try:
            pnl += float(r["pnl_usd"])
        except ValueError:
            pass
        breaks += bool(broken(r))
    n = len(rows)
    paper = sum(r["paper"].lower() in ("yes", "true", "1") for r in rows)
    print(f"trades: {n} (paper {paper}, live {n - paper})")
    if rs:
        print(f"win rate: {wins}/{len(rs)} = {wins / len(rs):.0%}")
        print(f"avg R (expectancy): {sum(rs) / len(rs):+.2f}")
        run = peak = dd = 0.0
        for r_ in rs:
            run += r_
            peak = max(peak, run)
            dd = max(dd, peak - run)
        print(f"max drawdown: {dd:.1f}R")
    print(f"pnl: {pnl:+.2f} usd")
    print(f"rule breaks: {breaks}/{n} = {breaks / n:.0%}")
    print("\n".join(rule_report(rows)))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
