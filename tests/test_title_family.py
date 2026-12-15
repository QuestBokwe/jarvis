"""Title families: jobs that are the same kind of role as a target title, under another name (2026-12-15)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import job_score  # noqa: E402
import titles  # noqa: E402

OPS = ["Operations Coordinator", "Administrative Assistant", "Program Coordinator", "Customer Success Associate",
       "Inventory Control Coordinator", "Junior Business Analyst"]
SEC = titles.base_titles(json.loads((ROOT / "examples" / "data" / "profile.json").read_text(encoding="utf-8")))


@pytest.mark.parametrize("posting,target", [
    ("Operations Specialist", "Operations Coordinator"), ("Logistics Coordinator", "Operations Coordinator"),
    ("Executive Assistant", "Administrative Assistant"), ("Scheduling Coordinator", "Administrative Assistant"),
    ("Program Assistant", "Program Coordinator"), ("Customer Support Representative", "Customer Success Associate"),
    ("Inventory Specialist", "Inventory Control Coordinator"), ("Business Analyst", "Junior Business Analyst"),
    ("Sales Associate", ""), ("Office Manager", ""), ("Marketing Coordinator", ""), ("Software Engineer", ""),
])
def test_business_family(posting, target):
    assert titles.similar(posting, OPS) == target


@pytest.mark.parametrize("posting,hit", [
    ("Cyber Defense Analyst", True), ("Help Desk Specialist", True), ("Security Operations Specialist", True),
    ("Enterprise Risk Management Intern", False), ("Logistics Intern", False), ("Business Operations Analyst", False),
    ("Financial Analyst", False),
])
def test_security_family_stays_narrow(posting, hit):
    assert bool(titles.similar(posting, SEC)) == hit


def test_score_gives_most_role_points_to_a_family_title():
    prof = {"target_roles": [], "target_jobs": OPS, "scoring": {"role_match": 20}}
    parts = dict((k, (v, w)) for k, v, w in job_score.score({"title": "Operations Specialist"}, prof, "")["parts"])
    assert parts["role_match"][0] == 17 and "Operations Coordinator" in parts["role_match"][1]
