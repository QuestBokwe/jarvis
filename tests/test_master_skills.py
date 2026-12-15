"""skill-finder's save step: a skill is added only with proof from the resume or the user's yes."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import master_skills as ms  # noqa: E402
import resume_check  # noqa: E402

MASTER = """# ALEX MORGAN
Chicago, IL | alex@example.com

## EXPERIENCE
### Customer Service Associate | Harbor Market | June 2023 - Present
- Balance register transactions and follow cash-handling procedures.
- Track inventory and alert the team when popular items need restocking.

## EDUCATION
### Lakeview State University | B.B.A. | May 2025

## SKILLS
- Tools: Microsoft Excel, PowerPoint
"""


@pytest.fixture
def master(tmp_path, monkeypatch):
    p = tmp_path / "master_resume.md"
    p.write_text(MASTER, encoding="utf-8")
    monkeypatch.setattr(ms, "MASTER", p)
    monkeypatch.setattr(ms, "EVIDENCE", tmp_path / "skills_evidence.md")
    return p


def test_add_with_proof_and_with_a_yes(master):
    d = date(2026, 12, 15)
    assert ms.add("Cash handling", "balance register   transactions and follow cash-handling procedures.", today=d).startswith("Added")
    assert ms.add("Square POS", confirmed=True, today=d).startswith("Added")
    text = master.read_text(encoding="utf-8")
    assert "## ADDITIONAL SKILLS" in text and "- Cash handling" in text and "- Square POS" in text
    assert text.index("## SKILLS") < text.index("## ADDITIONAL SKILLS")  # existing sections untouched
    ev = ms.EVIDENCE.read_text(encoding="utf-8")
    assert "Cash handling | shown by" in ev and "Square POS | you confirmed it" in ev


def test_refusals(master):
    with pytest.raises(ValueError, match="copied from your master"):
        ms.add("Payroll", "Ran payroll for 40 staff")  # not on the resume
    with pytest.raises(ValueError, match="say why"):
        ms.add("Payroll")  # no proof and no yes
    with pytest.raises(ValueError):
        ms.add("x" * 61, confirmed=True)
    assert ms.add("microsoft excel", confirmed=True).startswith("Already")
    assert "Payroll" not in master.read_text(encoding="utf-8")


def test_duplicates_and_remove(master):
    ms.add("Inventory tracking", "Track inventory and alert the team", today=date(2026, 12, 15))
    assert ms.add("inventory TRACKING", confirmed=True).startswith("Already")
    ms.add("Outlook", confirmed=True)
    assert ms.items() == ["Inventory tracking", "Outlook"]
    assert ms.remove("outlook") == "Removed: outlook" and ms.items() == ["Inventory tracking"]
    ms.remove("Inventory tracking")
    assert "## ADDITIONAL SKILLS" not in master.read_text(encoding="utf-8")


def test_claim_check_accepts_approved_skills_only(master, tmp_path):
    resume = tmp_path / "packet" / "resume.md"
    resume.parent.mkdir()
    resume.write_text(MASTER.replace("- Tools: Microsoft Excel, PowerPoint", "- Tools: Microsoft Excel, PowerPoint, Outlook, QuickBooks"),
                      encoding="utf-8")
    def fails():  # just the untraced words, not the quoted line
        return [f.split(":")[0] for f in resume_check.check(resume, master.read_text(encoding="utf-8"))[0]]
    assert any("Outlook" in f for f in fails())
    ms.add("Outlook", confirmed=True)
    left = fails()
    assert not any("Outlook" in f for f in left) and any("QuickBooks" in f for f in left)
