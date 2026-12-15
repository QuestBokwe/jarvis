"""A suburb listed in field.json local_terms is home, not relocation (2026-12-15: Downers Grove scored 3/10)."""
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import job_score  # noqa: E402

PROFILE = {"target_roles": [], "target_jobs": ["Operations Coordinator"], "locations": ["remote", "Chicago, IL area"],
           "scoring": {"role_match": 10, "skills_match": 55, "level_fit": 20, "location_fit": 10, "company_signals": 5}}
FACTS = {"title": "Operations Coordinator", "required": ["Excel"], "location": "Downers Grove, Illinois, United States"}


def loc_part(cfg):
    with mock.patch.object(job_score.field, "load", return_value=cfg):
        r = job_score.score(FACTS, PROFILE, "excel")
    return next(p for k, p, _ in r["parts"] if k == "location_fit")


def test_suburb_in_local_terms_gets_full_location_points():
    assert loc_part({"local_terms": ["chicago", "downers grove"]}) == 10


def test_suburb_not_listed_is_still_relocation():
    assert loc_part({"local_terms": ["chicago"]}) == 3


def test_wildcard_term_is_matched_without_the_star():
    assert loc_part({"local_terms": ["downers*"]}) == 10


def test_place_names_match_whole_words_only():
    assert loc_part({"local_terms": ["aurora"]}) == 3  # no Aurora in "Downers Grove, Illinois"
    with mock.patch.object(job_score.field, "load", return_value={"local_terms": ["lisle"]}):
        r = job_score.score({**FACTS, "location": "Carlisle, PA"}, PROFILE, "excel")
    assert next(p for k, p, _ in r["parts"] if k == "location_fit") == 3  # "lisle" inside "Carlisle" is not Lisle
