"""Jarvis is for every career level, not only students (2026-12-14). Student stays the default."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import field  # noqa: E402
import job_score  # noqa: E402
import jobspy_scout as js  # noqa: E402
import onboard_merge as om  # noqa: E402
import rejects  # noqa: E402

SENIOR = {"level": "senior", "years_experience": 10}


def t(s):
    return " " + s.lower() + " "


def test_default_is_the_student_rules():
    assert field.level({}) == "student" and field.max_years({}) == 3
    assert field.above_regex({}).search(t("Senior Security Engineer")) and not field.below_regex({}).search(t("SOC Intern"))


@pytest.mark.parametrize("title,above,below", [
    ("Senior Accountant", False, False), ("Lead Data Engineer", False, False), ("Principal Engineer", False, False),
    ("Director of Finance", False, False), ("Chief of Staff", False, False), ("Chief Financial Officer", True, False), ("VP Engineering", True, False),
    ("Accounting Intern", False, True), ("Senior Analyst, Strategic Finance", False, True), ("Associate Manager, Strategy", False, True), ("Associate Director, Strategy", False, False), ("Principal Analyst", False, False), ("Junior Developer", False, True), ("Entry-Level Analyst", False, True)])
def test_senior_user_titles(title, above, below):
    assert bool(field.above_regex(SENIOR).search(t(title))) == above
    assert bool(field.below_regex(SENIOR).search(t(title))) == below


def test_mid_user_drops_directors_and_interns_but_keeps_senior():
    mid = {"level": "mid"}
    assert not field.above_regex(mid).search(t("Senior Analyst")) and field.above_regex(mid).search(t("Director of IT"))
    assert field.below_regex(mid).search(t("IT Intern")) and field.years(mid) == 4 and field.max_years(mid) == 7


def test_years_reject_follows_level(monkeypatch):
    text = "Requirements: 8+ years of professional experience in accounting."
    assert rejects.dealbreaker(text) == "3+ years required"  # student default
    monkeypatch.setattr(field, "max_years", lambda cfg=None: 13)
    assert rejects.dealbreaker(text) == ""
    assert rejects.dealbreaker("15 years of relevant experience required") == "13+ years required"


def test_over_level_only_for_early_career(monkeypatch):
    text = "2+ years of experience required"
    assert js.over_level(text) == "2+ years required"
    monkeypatch.setattr(field, "early_career", lambda cfg=None: False)
    assert js.over_level(text) == ""


def test_level_points_for_a_senior(monkeypatch):
    monkeypatch.setattr(field, "level", lambda cfg=None: "senior")
    monkeypatch.setattr(field, "years", lambda cfg=None: 10)
    monkeypatch.setattr(field, "max_years", lambda cfg=None: 13)
    lp = job_score.level_points
    assert lp("Senior Accountant", "", 7, 20)[1] == 20
    assert lp("Senior Director, Finance", "senior", None, 20)[1] == 15  # title beats the guessed level
    assert lp("Accounting Intern", "intern", None, 20)[1] == round(20 * 0.3)
    assert lp("Accountant", "", 15, 20)[1] == 0 and lp("Accountant", "", None, 20)[1] == 12


def test_merge_keeps_senior_titles_for_a_senior():
    lanes = [("job-titles", {"titles": [{"title": "Senior Accountant", "kind": "job"}, {"title": "Accounting Manager", "kind": "job"},
                                        {"title": "Junior Accountant", "kind": "job"}, {"title": "Audit Intern", "kind": "intern"},
                                        {"title": "Chief Financial Officer", "kind": "job"}]})]
    assert om.merge(lanes, "senior")["target_jobs"] == ["Senior Accountant", "Accounting Manager"]
    assert om.merge(lanes, "senior")["target_roles"] == []
    student = om.merge(lanes)
    assert student["target_jobs"] == ["Junior Accountant"] and student["target_roles"] == ["Audit Intern"]
