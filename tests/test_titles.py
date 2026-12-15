"""Every name for each target title (The user 2026-12-08). No network.
Run: python -m pytest -q
"""
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import job_score  # noqa: E402
import jobspy_scout as js  # noqa: E402
import scout_queries as sq  # noqa: E402
import titles  # noqa: E402

PROFILE = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
ALIASES = {"Help Desk Technician": ["Service Desk Analyst", "IT Associate", "help desk technician"],
           "SOC Analyst Intern": ["SOC Intern", "Cybersecurity Co-op"]}


class Titles(unittest.TestCase):
    def test_expand_keeps_order_and_drops_case_duplicates(self):
        out = titles.expand(["Help Desk Technician", "SOC Analyst Intern"], ALIASES)
        self.assertEqual(out, ["Help Desk Technician", "Service Desk Analyst", "IT Associate",
                               "SOC Analyst Intern", "SOC Intern", "Cybersecurity Co-op"])

    def test_every_alias_key_is_a_profile_title(self):  # a typo in a key would silently drop its names
        self.assertEqual(titles.unknown_keys(PROFILE), [])

    def test_real_file_covers_every_profile_title(self):
        a = titles.load_aliases()
        for t in PROFILE["target_roles"] + PROFILE["target_jobs"]:
            self.assertTrue(a.get(t), f"no other names for {t}")

    def test_rotate_covers_everything_over_days(self):
        xs = [f"t{i}" for i in range(50)]
        seen = set()
        for d in range(4):
            day = titles.rotate(xs, 16, date(2026, 12, 8 + d))
            self.assertEqual(len(day), 16)
            seen |= set(day)
        self.assertEqual(seen, set(xs))
        self.assertEqual(titles.rotate(xs[:5], 16), xs[:5])

    def test_level_3_support_is_senior(self):  # 2026-12-08 live run: "Level 3 IT Support Technician" passed
        for t in ("Level 3 IT Support Technician", "Tier 3 Help Desk", "Tier III Support"):
            self.assertTrue(js.wrong_level_or_field(" " + t.lower() + " "), t)
        for t in ("Tier 1 Support Specialist", "Level 1 Support", "IT Helpdesk Specialist 1"):
            self.assertFalse(js.wrong_level_or_field(" " + t.lower() + " "), t)

    def test_no_alias_is_senior_or_physical_security(self):
        for name in titles.all_titles(PROFILE):
            t = " " + name.lower().replace("-", " ") + " "
            self.assertFalse(js.wrong_level_or_field(t), name)


class Queries(unittest.TestCase):
    def test_quoting(self):
        self.assertEqual(sq._quoted("SOC Analyst Intern"), '"SOC Analyst intern"')
        self.assertEqual(sq._quoted("Cybersecurity Co-op"), '"Cybersecurity Co-op"')

    def test_web_batches_use_aliases_capped_daily(self):
        b = sq.batches(PROFILE, "", 6, date(2026, 12, 8))
        role_q = [q for x in b for q in x if q.startswith('"')]
        self.assertEqual(len(role_q), sq.ROLE_CAP)
        names = titles.all_titles(PROFILE, "interns")
        seen = set()
        for d in range(-(-len(names) // sq.ROLE_CAP)):
            for x in sq.batches(PROFILE, "", 6, date(2026, 12, 8 + d)):
                seen |= {q.split('"')[1].lower() for q in x if q.startswith('"')}
        self.assertEqual(seen, {sq._quoted(n).strip('"').lower() for n in names})

    def test_jobspy_searches_a_capped_slice_of_job_names(self):
        got = {}
        fake = lambda terms, *a, **kw: got.setdefault("terms", terms) and []  # noqa: E731
        with mock.patch.object(js, "search", fake), mock.patch.object(js, "classify", lambda r, k: {"pass": [], "dup": 0, "stale": 0}):
            js.scan(jobs=True)
        names = set(titles.all_titles(PROFILE, "jobs"))
        title_terms = [t for t in got["terms"] if t in names]
        self.assertEqual(len(title_terms), js.TERM_CAP)


class Scorer(unittest.TestCase):
    def test_alias_title_gets_full_role_points(self):  # 2026-12-08: support jobs scored as "adjacent"
        for title in ("Service Desk Analyst", "IT Associate", "Tier 1 SOC Analyst", "Identity Analyst"):
            res = job_score.score({"title": title, "required": []}, PROFILE, "")
            role = next(p for p in res["parts"] if p[0] == "role_match")
            self.assertEqual(role[1], res["weights"]["role_match"], title)  # full role points
            self.assertIn("matches target role", role[2], title)


if __name__ == "__main__":
    unittest.main()
