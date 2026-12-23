"""The same skill in other words counts (2026-12-22: "US GAAP" and "Microsoft Excel" scored as missing on a resume
that lists GAAP and Excel, so JPMorgan got 59 instead of 81 and no packet)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from job_score import skill_match  # noqa: E402

PLAIN = "excel, gaap, reconciliations, accounts payable, accruals and prepaid amortization, general ledger accounting, journal entries"
SHOWN = PLAIN + ", excel pivot tables and xlookup/vlookup"


@pytest.mark.parametrize("skill", ["US GAAP", "U.S. GAAP", "Strong knowledge of US GAAP", "Microsoft Excel", "MS Excel", "Microsoft Office",
                                   "Account reconciliation", "Journal entry", "Accrual accounting"])
def test_same_skill_in_other_words(skill):
    assert skill_match(skill, PLAIN)


@pytest.mark.parametrize("skill", ["Microsoft Access", "Microsoft Dynamics", "Microsoft Word", "IFRS", "US GAAP and SEC reporting", "Microsoft Excel macros"])
def test_a_different_or_bigger_skill_is_still_missing(skill):
    assert not skill_match(skill, PLAIN + ", access control")


def test_advanced_excel_needs_an_advanced_feature_on_the_resume():
    assert skill_match("Advanced Excel", SHOWN) and skill_match("Advanced Microsoft Excel skills", SHOWN)
    assert not skill_match("Advanced Excel", PLAIN)
