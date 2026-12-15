#!/usr/bin/env python3
"""Which skills do the jobs I want keep asking for that my resume lacks? Added 2026-12-08
(idea from ai-job-search's /upskill). Descriptive only; changes nothing but its report.

  python scripts/skill_gaps.py            ranked gaps across every data/scores/*.md
  python scripts/skill_gaps.py --write    also write data/skill_gaps.md (one page)

Each score file keeps the facts the scorer used. They are rescored against TODAY's master
resume, so a gap closed by a new lab or bullet drops out on the next run. Items are grouped
into themes (SIEM covers Splunk, Sentinel, QRadar...); anything without a theme is listed as is.
Soft skills and eligibility lines are never counted (the scorer already sets them aside).
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import job_score  # noqa: E402

SCORES = ROOT / "data" / "scores"
OUT = ROOT / "data" / "skill_gaps.md"

# Theme -> pattern. Grouping only: a theme never claims a skill, it just counts asks together.
THEMES = [
    ("SIEM (Splunk, Sentinel, QRadar, Chronicle)", r"\bsiem\b|splunk|sentinel\b|qradar|chronicle|arcsight|elastic|\belk\b|log management"),
    ("EDR / endpoint security", r"\bedr\b|endpoint detection|crowdstrike|sentinelone|defender for endpoint|carbon black|endpoint (security|protection)"),
    ("Phishing / email security", r"phish|email security|proofpoint|mimecast"),
    ("Threat intel / hunting / ATT&CK", r"threat (intel|hunt)|\bttps?\b|mitre|att&ck|attacker tactics|ioc"),
    ("SOC / alert triage / incident response", r"\bsoc\b|alert|triage|incident (response|detection|handling|management)|security (events|monitoring)|detection"),
    ("Networking (TCP/IP, firewalls, DNS)", r"tcp|\bip\b|network(ing)? (fundamentals|protocols|technolog|concepts|security)|firewall|routing|switch|dns|dhcp|vpn|\blan\b|\bwan\b|ccna|network\+"),
    ("Active Directory / Windows admin", r"active directory|\bad\b|group policy|\bgpo\b|ldap|windows server"),
    ("Ticketing / ITSM (ServiceNow)", r"ticket|servicenow|\bitsm\b|jira service|help ?desk software|itil"),
    ("Virtualization", r"virtuali|vmware|hyper-v|proxmox|virtualbox"),
    ("Git / version control", r"\bgit\b|github|version control"),
    ("Cloud beyond AWS (Azure, GCP)", r"\bazure\b(?! ad)|\bgcp\b|google cloud"),
    ("Vulnerability management", r"vulnerab|tenable|qualys|rapid7|patch"),
    ("GRC / frameworks (ISO, SOC 2, RMF)", r"iso 27001|soc 2|\brmf\b|risk management framework|\bgrc\b|compliance|audit|risk assessment"),
    ("Scripting / programming", r"script|programming|coding|\bjava\b|javascript|\bc\+\+|\bsql\b|\bgo\b|golang"),
    ("Forensics", r"forensic"),
    ("Hardware / desktop support", r"hardware|desktop support|imaging|printer|peripheral|mobile device|\bmdm\b|intune"),
]


def facts_from(md):
    m = re.search(r"Facts used.*?```\s*(\{.*?\})\s*```", md, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def theme(item):
    t = item.lower()
    return next((name for name, pat in THEMES if re.search(pat, t)), None)


# Degree and major lines: an education requirement, not a skill to learn. The scorer still counts them.
DEGREE = re.compile(r"\b(degree|diploma|bachelor'?s?|master'?s|coursework|college or university|accredited|majors?|majoring)\b", re.I)
MAJORS = re.compile(r"^\W*((computer|information|data|business|management|cyber|electrical|software)\s*)?"
                    r"(science|engineering|systems|analytics|cybersecurity|mathematics|accounting|business administration|"
                    r"information technology|cyber ?security)(\s*(,|or|and|/)\s*(a |or )?related( field)?s?)?\W*$", re.I)


def is_skill(item):
    """False for degree, bare major and attitude lines."""
    return not (DEGREE.search(item) or MAJORS.match(item) or job_score.is_attitude(item))


def rollup(files=None, profile=None, text=None):
    """-> (n_jobs, {theme_or_item: {"req": set(ids), "pref": set(ids), "asks": [str]}})"""
    profile = profile or job_score.load_profile()
    text = text if text is not None else job_score.resume_text()
    files = sorted(SCORES.glob("*.md")) if files is None else files
    gaps, n = defaultdict(lambda: {"req": set(), "pref": set(), "asks": []}), 0
    for f in files:
        facts = facts_from(Path(f).read_text(encoding="utf-8"))
        if not facts:
            continue
        n += 1
        res = job_score.score(facts, profile, text)
        for kind, items in (("req", res["missing_required"]), ("pref", res["missing_preferred"])):
            for item in items:
                if not is_skill(item):
                    continue
                key = theme(item) or item.strip().lower()
                gaps[key][kind].add(Path(f).stem)
                if len(gaps[key]["asks"]) < 3 and item not in gaps[key]["asks"]:
                    gaps[key]["asks"].append(item)
    return n, gaps


def ranked(gaps):
    """Jobs that require it first, then all jobs that ask for it at all."""
    return sorted(gaps.items(), key=lambda kv: (-len(kv[1]["req"]), -len(kv[1]["req"] | kv[1]["pref"]), kv[0]))


def report(n, gaps, top=15):
    lines = [f"# Skill gaps across {n} scored jobs", "",
             "Rescored against today's master resume. Required = jobs that list it as required.", "",
             "| Rank | Skill | Required in | Asked in (any) | Example wording |", "|---|---|---|---|---|"]
    for i, (k, v) in enumerate(ranked(gaps)[:top], 1):
        ex = "; ".join(a[:60] for a in v["asks"][:2]).replace("|", "/")
        name = k if len(k) <= 50 else k[:47] + "..."
        lines.append(f"| {i} | {name} | {len(v['req'])} of {n} | {len(v['req'] | v['pref'])} of {n} | {ex} |")
    return "\n".join(lines) + "\n"


def main(argv):
    n, gaps = rollup()
    out = report(n, gaps)
    print(out)
    if "--write" in argv:
        OUT.write_text(out, encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
