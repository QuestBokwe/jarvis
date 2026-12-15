"""Priority 5 tests: explainable score, bands, required vs preferred, soft skills, save.
Uses a fixed fake profile and resume text, never real data.
Run: python -m pytest -q
"""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import job_score  # noqa: E402
from test_scripts import Sandbox  # noqa: E402

PROFILE = {"target_roles": ["SOC Analyst Intern", "Cybersecurity Intern"], "locations": ["remote", "Morgantown, WV area"],
           "employment_type": "internship",
           "scoring": {"role_match": 35, "skills_match": 30, "level_fit": 20, "location_fit": 10, "company_signals": 5}}
RESUME = ("security+ python pytest fastapi aws ec2 microsoft entra id (azure ad) conditional access and mfa "
          "rbac and least privilege network traffic analysis wireshark nessus nist csf owasp top 10 b.s., cybersecurity")
BASE = {"title": "Cybersecurity Intern", "required": ["Python", "Wireshark"], "preferred": ["Splunk"],
        "level": "intern", "employment_type": "internship", "work_mode": "remote",
        "pay_listed": True, "direct_employer": True, "named_contact": True}


def s(**over):
    return job_score.score(BASE | over, PROFILE, RESUME)


class Score(unittest.TestCase):
    def test_parts_add_up_and_each_has_a_reason(self):
        r = s()
        self.assertEqual(r["score"], sum(p for _, p, _ in r["parts"]))
        self.assertEqual([k for k, _, _ in r["parts"]],
                         ["role_match", "skills_match", "level_fit", "location_fit", "company_signals"])
        self.assertTrue(all(why for _, _, why in r["parts"]))

    def test_soc_chip_title_is_not_security_operations(self):  # Qualcomm 2026-12-08
        hw = s(title="Hardware (CPU, GPU, SoC, Digital Design) Engineering Intern")["parts"][0]
        self.assertNotIn("SOC", hw[2])
        self.assertIn("SOC", s(title="SOC Analyst Intern")["parts"][0][2])

    def test_same_facts_same_score(self):
        self.assertEqual(s()["score"], s()["score"])

    def test_bands(self):
        self.assertEqual([job_score.band(x) for x in (100, 80, 79, 70, 69, 55, 54, 0)],
                         ["strong", "strong", "potential", "potential", "stretch", "stretch", "poor", "poor"])

    def test_missing_preferred_costs_at_most_twenty_percent_of_skills(self):
        full = s(preferred=["Python"])["score"]
        none = s(preferred=["Splunk", "CrowdStrike", "Okta"])["score"]
        self.assertLessEqual(full - none, 6)
        self.assertEqual(s(preferred=[])["score"], full)  # nothing listed is not a penalty

    def test_missing_required_costs_more_than_missing_preferred(self):
        miss_req = s(required=["Python", "Splunk"], preferred=["Wireshark"])
        miss_pref = s(required=["Python", "Wireshark"], preferred=["Splunk"])
        self.assertLess(miss_req["score"], miss_pref["score"])
        self.assertEqual(miss_req["missing_required"], ["Splunk"])

    def test_aliases_and_word_forms(self):
        r = s(required=["Azure Active Directory", "packet analysis", "Bachelor's in Cybersecurity",
                        "networking fundamentals"])
        self.assertEqual(r["missing_required"], [], r)

    def test_examples_in_a_phrase(self):
        self.assertEqual(s(required=["web application vulnerabilities (injection, Wireshark)"])["missing_required"], [])
        self.assertEqual(s(required=["packet tools like Wireshark, tcpdump"])["missing_required"], [])
        self.assertEqual(s(required=["Scripting experience in one or more of: Python, Bash, PowerShell"])["missing_required"], [])
        self.assertEqual(s(required=["SIEM (Splunk, QRadar)"])["missing_required"], ["SIEM (Splunk, QRadar)"])

    def test_enrollment_principles_and_protocol_aliases(self):
        r = s(required=["enrollment in an accredited college or university baccalaureate program",
                        "Basic understanding of information security principles",
                        "common security vulnerabilities", "Knowledge of network protocols"])
        self.assertEqual(r["missing_required"], [], r)

    def test_or_lists_any_item_counts(self):
        r = s(required=["Hands-on experience with Okta, Active Directory, and/or Microsoft Entra ID",
                        "workflow automation or Python"])
        self.assertEqual(r["missing_required"], [], r)
        self.assertEqual(s(required=["Okta or Ping"])["missing_required"], ["Okta or Ping"])
        yrs = "1-3 years of experience in IAM, IT support, or cybersecurity"
        self.assertEqual(s(required=[yrs])["missing_required"], [yrs])  # years line never matches via 'or'

    def test_associate_degree_alias(self):
        req = ["Associate degree in Information Technology or technical-related field"]
        r = job_score.score(BASE | {"required": req}, PROFILE, RESUME + " a.a.s., cybersecurity")
        self.assertEqual(r["missing_required"], [], r)
        self.assertEqual(s(required=req)["missing_required"], req)  # no A.A.S. on resume, no match
        req2 = ["Associate's degree in Information Technology, Computer Science, or related field"]
        self.assertEqual(job_score.score(BASE | {"required": req2}, PROFILE, RESUME + " a.a.s., cybersecurity")["missing_required"], [])

    def test_work_authorization_is_not_a_skill(self):
        r = s(required=["Python", "Wireshark", "Authorization to work in the United States"])
        self.assertEqual(r["score"], s()["score"])
        self.assertEqual(r["missing_required"], [])

    def test_title_parens_and_helpdesk(self):  # 2026-12-01: "(NOC)" was dropped, "Helpdesk" scored 0
        prof = PROFILE | {"target_jobs": ["Help Desk Technician"]}
        noc = job_score.score(BASE | {"title": "Network Operations Center (NOC) Engineer I"}, prof, RESUME)
        self.assertIn("noc", noc["parts"][0][2])
        hd = job_score.score(BASE | {"title": "Helpdesk Analyst"}, prof, RESUME)
        self.assertGreater(hd["parts"][0][1], 0)

    def test_availability_and_zero_years_not_skills(self):
        r = s(required=["Python", "Wireshark", "0-5 years related technical or help desk experience",
                        "Ability to work flexible schedule to include evenings, weekends and holidays"])
        self.assertEqual(r["missing_required"], [])
        self.assertEqual(s(title="Cybersecurity Analyst", level="", years_required=0)["parts"][2][2], "entry level")

    def test_enrollment_gpa_interest_not_skills(self):  # 2026-12-01: CME degree line scored as a missing skill
        r = s(required=["Python", "Wireshark",
                        "Currently pursuing a college/university degree in computer science, cybersecurity, or another related field",
                        "Minimum 3.0 cumulative GPA", "Currently enrolled students seeking at least a bachelor's degree",
                        "Interest in cybersecurity, security operations, and technology"])
        self.assertEqual(r["missing_required"], [])
        self.assertEqual(r["score"], s()["score"])
        self.assertFalse(job_score.is_soft("Bachelor's degree in Information Security"))  # completed degree stays a requirement

    def test_hours_standing_office_lines_not_skills(self):  # 2026-12-01: Adient, TD SYNNEX, Ibotta
        r = s(required=["Python", "Wireshark",
                        "Available to work up to 40 hours per week",
                        "Available to work full time, 40 hours per week, for the full 10-week program",
                        "Current undergraduate student with junior standing or above by summer 2027",
                        "Able to work from one of the listed locations on a hybrid schedule of three plus days per week in office",
                        "Proven ability to think creatively and implement ideas from start to finish"])
        self.assertEqual(r["missing_required"], [])
        self.assertEqual(r["score"], s()["score"])
        self.assertFalse(job_score.is_soft("Familiarity with AI tools (Claude, etc)"))  # a real skill stays scored

    def test_eligibility_and_attitude_lines_not_skills(self):  # 2026-12-05: Thrivent scored 0/6
        r = s(required=["Python", "Wireshark",
                        "Current Junior (Dec. 2027 through May 2028 graduation date) in an undergraduate degree program",
                        "High technical aptitude", "Strong problem identification and analytical skills",
                        "A proven teammate with high technical capability",
                        "Open to intern full-time during normal business hours",
                        "Ability to work in the United States for indefinite period without sponsorship"])
        self.assertEqual(r["missing_required"], [])
        self.assertEqual(r["score"], s()["score"])
        self.assertFalse(job_score.is_soft("Basic knowledge of SQL and relational databases"))  # real skill stays scored

    def test_legally_permitted_to_work_not_a_skill(self):  # 2026-12-06: Home Depot scored it missing
        for line in ["Must be legally permitted to work in the United States",
                     "Must be eligible to work in the U.S.", "Legal right to work in the US"]:
            self.assertTrue(job_score.is_soft(line), line)
        r = s(required=["Python", "Wireshark", "Must be legally permitted to work in the United States"])
        self.assertEqual(r["missing_required"], [])
        self.assertEqual(r["score"], s()["score"])

    def test_diploma_and_team_pressure_lines_not_skills(self):  # 2026-12-05: CSAA help desk
        r = s(required=["Python", "Wireshark", "Must have GED or high school diploma",
                        "Must be able to work well in a team environment, as well as on an individual basis",
                        "Ability to work in a real-time and sometimes high pressure production environment"])
        self.assertEqual(r["missing_required"], [])
        self.assertFalse(job_score.is_soft("Knowledge of basic hardware configuration"))

    def test_brand_alone_does_not_match_its_products(self):  # 2026-12-01: Adient Excel/SharePoint line matched via Entra ID
        t = "microsoft entra id, microsoft graph, python"
        self.assertFalse(job_score.skill_match("Strong Microsoft skills, including Excel, SharePoint, Teams", t))
        self.assertTrue(job_score.skill_match("Microsoft skills, including Excel, Entra ID", t))
        self.assertTrue(job_score.skill_match("Microsoft Entra ID (Azure AD)", t))

    def test_part_time_internship_not_penalized(self):
        self.assertEqual(s(employment_type="part-time")["parts"][2][1], 20)
        self.assertLess(s(level="entry", employment_type="contract")["parts"][2][1], 20)

    def test_target_jobs_and_part_time_jobs(self):
        prof = PROFILE | {"target_jobs": ["SOC Analyst"], "employment_types": ["internship", "part-time"]}
        job = BASE | {"title": "SOC Analyst I", "level": "entry", "employment_type": "part-time"}
        r = job_score.score(job, prof, RESUME)
        self.assertEqual(r["parts"][0][1], 35)
        self.assertEqual(r["parts"][2][1], 20)
        ft = job_score.score(job | {"employment_type": "full-time"}, prof, RESUME)
        self.assertEqual(ft["parts"][2][1], 14)  # full-time during school costs 30% of level

    def test_no_dishonest_alias(self):
        self.assertEqual(s(required=["SIEM"])["missing_required"], ["SIEM"])

    def test_general_wordings_match_real_resume_lines(self):  # 2026-12-08: Meta, Oceaneering, Nissan
        r = "python linux microsoft excel, powerpoint"
        for skill in ("Coding/scripting in one or more general purpose languages",
                      "Proficiency in 1 or more operating systems", "Microsoft Office"):
            self.assertTrue(job_score.skill_match(skill, r), skill)
        self.assertFalse(job_score.skill_match("Microsoft Office", "python linux"))
        # No deeper OS claim from "operating systems" alone.
        self.assertFalse(job_score.skill_match("operating systems, file systems, and memory structures", r))
        for line in ("Students entering their Junior or Senior year at the start of the upcoming academic term",
                     "Must be in the process of obtaining a BS or MS in Computer Science or related field"):
            self.assertTrue(job_score.is_soft(line), line)

    def test_soft_skills_listed_not_scored(self):
        a = s(required=["Python", "Wireshark", "strong communication skills", "troubleshooting"])
        self.assertEqual(a["score"], s()["score"])
        self.assertIn("strong communication skills", a["soft"])

    def test_role_level_location_rules(self):
        self.assertEqual(s()["parts"][0][1], 35)
        self.assertEqual(s(title="Security Engineer Intern")["parts"][0][1], 35)  # field, not exact title, counts (2026-11-29)
        self.assertEqual(s(required=[], preferred=[])["parts"][1][1], 15)  # no skills listed: half credit
        self.assertEqual(s(title="Marketing Intern")["parts"][0][1], 0)
        self.assertEqual(s(level="", years_required=6)["parts"][2][1], 0)
        self.assertEqual(s(level="", title="Senior SOC Analyst")["parts"][2][1], 3)
        self.assertEqual(s(work_mode="onsite", location="Morgantown, WV")["parts"][3][1], 10)
        self.assertEqual(s(work_mode="onsite", location="Austin, TX")["parts"][3][1], 3)
        self.assertEqual(s(staffing_agency=True)["parts"][4][1], 3)  # pay + contact, not direct


class LogisticsLines(unittest.TestCase):
    def test_office_days_pay_and_slogans_are_not_skills(self):
        """2026-12-13: The Clearing House and T-Mobile lost points on these lines."""
        for ln in ["Employees in this position will report to the office 3 days per week.",
                   "New York Salary Announcement: The anticipated hourly wage rate for this position is $23.00 - $25.00.",
                   "Intern wages range from $27/hour to $50/hour.", "At least 18 years of age",
                   "Relocation assistance will be provided to program participants.", "Never stop growing!"]:
            self.assertTrue(job_score.is_soft(ln), ln)
        for ln in ["Current enrollment in a college or university", "Able to thrive in a fast-paced environment",
                   "Pay Rate: $55.00 per hour", "Builds Trust", "Customer Focus"]:
            self.assertTrue(job_score.is_soft(ln), ln)
        for ln in ["Foundational knowledge of computer networking", "Familiarity with Linux", "Experience with Python",
                   "Zero trust architecture", "Data integrity checks in SQL"]:
            self.assertFalse(job_score.is_soft(ln), ln)


class Save(Sandbox):
    def test_save_writes_tracker_and_explanation(self):
        (self.root / "data" / "profile.json").write_text(json.dumps(PROFILE), encoding="utf-8")
        (self.root / "data" / "master_resume.md").write_text(RESUME, encoding="utf-8")
        self.run_script("tracker.py", "add", json.dumps({"id": "a-1", "company": "Acme", "role": "Cybersecurity Intern",
                                                         "status": "found"}))
        r = self.run_script("job_score.py", json.dumps(BASE), "--save", "a-1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("NEXT: build the packet for a-1 now", r.stdout)  # 70+ packets build without asking
        show = self.run_script("tracker.py", "show", "a-1").stdout
        self.assertIn("score_band: strong", show)
        self.assertIn("missing preferred", (self.root / "data" / "scores" / "a-1.md").read_text(encoding="utf-8"))
        self.assertNotEqual(self.run_script("job_score.py", json.dumps(BASE), "--save", "nope").returncode, 0)


if __name__ == "__main__":
    unittest.main()
