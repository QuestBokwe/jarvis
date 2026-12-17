"""usajobs: federal Pathways reader (added 2026-12-08). No network, no key.
Run: python -m pytest -q
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import usajobs as uj  # noqa: E402


def item(title, text, url):
    return {"MatchedObjectDescriptor": {
        "PositionTitle": title, "PositionURI": url, "OrganizationName": "CISA", "PositionLocationDisplay": "Washington, DC",
        "PublicationStartDate": "2026-12-07T00:00:00", "ApplicationCloseDate": "2026-12-20T23:59:59",
        "QualificationSummary": text, "UserArea": {"Details": {"JobSummary": "Pathways intern"}}}}


class UsaJobs(unittest.TestCase):
    def test_no_key_means_setup_message_not_a_failure(self):
        with mock.patch.object(uj, "creds", return_value=None):
            hits, st = uj.scan(7)
        self.assertIsNone(hits)
        self.assertIn("developer.usajobs.gov", st["setup"])

    def test_citizenship_postings_counted_and_kept(self):
        page = {"SearchResult": {"SearchResultItems": [
            item("IT Specialist (Student Trainee)", "Must be a U.S. citizen to apply.", "https://www.usajobs.gov/job/1"),
            item("Cybersecurity Student Trainee", "Students enrolled in a bachelor's program.", "https://www.usajobs.gov/job/2")]}}
        with mock.patch.object(uj.js, "screen", side_effect=lambda c: (c, 0, [])), \
                mock.patch.object(uj.tracker, "load", return_value=[]), \
                mock.patch.object(uj.js, "classify", side_effect=lambda rows, c: {"pass": c, "dup": 0, "stale": 0}):
            hits, st = uj.scan(7, fetch=lambda u, k, e: page, cred=("k", "e"))
        self.assertEqual(st["citizen"], 1)
        self.assertEqual([h["role"] for h in hits], ["IT Specialist (Student Trainee)", "Cybersecurity Student Trainee"])
        self.assertEqual((hits[1]["posted_date"], hits[0]["deadline"]), ("2026-12-07", "2026-12-20"))


if __name__ == "__main__":
    unittest.main()
