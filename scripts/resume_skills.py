#!/usr/bin/env python3
"""The skills on a master resume, whatever its layout. Used by every scanner and the web-search builder.

Reads every section whose heading mentions SKILLS (SKILLS, TECHNICAL SKILLS, ADDITIONAL SKILLS from the
skill-finder...) and splits it into single skills. Handles both
  - Tools: Excel, PowerPoint, Salesforce          (labeled lines)
  Microsoft Excel, PowerPoint, and Word; data organization; customer service   (plain lists)
  - Cash handling                                  (one skill per line)

  python scripts/resume_skills.py      print what Jarvis reads from data/master_resume.md
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER = ROOT / "data" / "master_resume.md"
HEAD = re.compile(r"^\s*#{0,3}\s*([A-Z][A-Z &/+\-]{2,40})\s*$")
NOT_SKILL = {"and", "or", "etc", "coursework", "basic", "advanced", "intermediate", "proficient", "familiar"}
# Everyday words that are fine inside a skill ("store opening and closing") but match almost any posting when
# a split leaves them alone. Dropped only when they come from a split or parentheses, never when listed as-is.
LOOSE = {"closing", "opening", "charts", "chart", "recommendations", "findings", "drive", "docs", "sheets", "calendar",
         "returns", "presenting", "reports", "reporting", "data", "management", "operations", "service", "support",
         "systems", "tools", "software", "email", "communication", "planning", "processing", "analysis", "teams"}


def sections(text):
    """-> list of (heading, [lines]) for headings that mention SKILL. A heading is a '#' line or an
    ALL CAPS line on its own."""
    out, cur = [], None
    for line in (text or "").splitlines():
        m = HEAD.match(line)
        if m and (line.lstrip().startswith("#") or line.strip().isupper()):
            cur = (m.group(1).strip(), []) if "SKILL" in m.group(1).upper() else None
            if cur:
                out.append(cur)
            continue
        if line.lstrip().startswith("#"):
            # Resumes converted from Word put '#' on every line: '# Tools: Excel, Outlook' is a skill line.
            if cur is not None and re.match(r"^\s*#+\s*[^:]{1,40}:\s*\S", line):
                cur[1].append(re.sub(r"^\s*#+\s*", "", line))
                continue
            cur = None  # any other '#' heading ends the section
            continue
        if cur is not None:
            cur[1].append(line)
    return out


def items(text):
    """-> [(label or '', skill as written)] in resume order. 'Microsoft Excel, PowerPoint, and Word' gives
    'Microsoft Excel', 'PowerPoint', 'Word'; parentheses stay attached ('Excel (pivot tables)')."""
    out = []
    for _, lines in sections(text):
        for line in lines:
            line = re.sub(r"<!--.*?-->", "", line)
            line = re.sub(r"^[\s\-*•]+", "", line).strip()
            if not line:
                continue
            label = ""
            m = re.match(r"^([^:,;()]{1,40}):\s*(.+)$", line)
            if m:
                label, line = m.group(1).strip("* "), m.group(2)
            for part in re.split(r"[,;|•](?![^(]*\))", line):
                part = re.sub(r"^\s*(and|or|&)\s+", "", part.strip(" .*"), flags=re.I).strip()
                if part and len(part) <= 60 and part.lower() not in NOT_SKILL:
                    out.append((label, part))
    return out


def terms(text):
    """Lower-case search terms: each skill, plus the names inside parentheses and after 'Microsoft ':
    'Microsoft Entra ID (Azure AD)' -> 'microsoft entra id', 'entra id', 'azure ad'."""
    found = set()
    for _, item in items(text):
        item = item.lower()
        inner = re.findall(r"\(([^)]*)\)", item)
        base = re.sub(r"\s*\([^)]*\)", "", item).strip()
        parts = [base] + [x.strip() for i in inner for x in re.split(r",|\+", i)]
        if " and " in base:  # 'conditional access and mfa' -> both
            parts += [x.strip() for x in base.split(" and ")]
        if base.startswith("microsoft "):
            parts.append(base[len("microsoft "):])
        for i, t in enumerate(parts):
            t = re.sub(r"\s+(labs|lifecycle)$", "", t).strip()
            if len(t) < 2 or t in NOT_SKILL or (i > 0 and t in LOOSE):
                continue
            found.add(t)
    if re.search(r"security\+", text or "", re.I):
        found.add("security+")
    return sorted(found)


def top(text, limit=6):
    """A few skills worth searching on: the first of each labeled group, else the first ones listed.
    Short names win; '(coursework)' skills are left out of searches."""
    got, seen_labels = [], set()
    for label, item in items(text):
        if "coursework" in item.lower():
            continue
        name = re.sub(r"\(.*?\)", "", item).strip()
        if not name or len(name) > 30:
            continue
        if label:
            if label in seen_labels:
                continue
            seen_labels.add(label)
        got.append(name)
    if re.search(r"security\+", text or "", re.I) and "Security+" not in got:
        got.insert(0, "Security+")
    return list(dict.fromkeys(got))[:limit]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t = MASTER.read_text(encoding="utf-8") if MASTER.exists() else ""
    print(f"{len(terms(t))} skill terms: {', '.join(terms(t))}")
    print(f"searched first: {', '.join(top(t, 8))}")
