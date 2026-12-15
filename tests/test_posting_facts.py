"""posting_facts: bulk scoring of list leads (added 2026-12-08). No network.
Run: python -m pytest -q
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import posting_facts as pf  # noqa: E402

DOC = ("<p>About us</p><p>We build things.</p><h3>Responsibilities</h3><ul><li>Monitor alerts</li></ul>"
       "<p><strong>Your Toolkit:</strong></p><ul><li>Experience with Python or Bash</li>"
       "<li>Knowledge of networking concepts</li></ul>"
       "<p>Nice to Have:</p><ul><li>Security+ certification</li></ul><p>Benefits</p><ul><li>Free lunch daily</li></ul>")


class Extract(unittest.TestCase):
    def test_sections_copied_as_written(self):
        req, pref = pf.extract(DOC)
        self.assertEqual(req, ["Experience with Python or Bash", "Knowledge of networking concepts"])
        self.assertEqual(pref, ["Security+ certification"])

    def test_bullet_that_names_experience_is_not_a_header(self):
        req, _ = pf.extract("<h3>Requirements</h3><li>Experience with Splunk</li><li>Knowledge of TCP/IP</li>")
        self.assertEqual(req, ["Experience with Splunk", "Knowledge of TCP/IP"])

    def test_inline_header(self):
        req, _ = pf.extract("<p>Required: Python, SQL and Linux</p>")
        self.assertEqual(req, ["Python, SQL and Linux"])


class Dealbreak(unittest.TestCase):
    def test_graduation_window(self):
        self.assertTrue(pf.dealbreak("Candidates must graduate between December 2026 and June 2027."))
        # Navy Federal 2026-12-08: "December 2027 or later" admits May 2028
        self.assertEqual(pf.dealbreak("have an anticipated graduation date of December 2027 or later."), "")
        self.assertEqual(pf.dealbreak("expected graduation date in Winter 2027/Spring 2028"), "")

    def test_coursework_years_are_not_experience(self):  # Auto-Owners 2026-12-08
        self.assertEqual(pf.dealbreak("a related field, with at least two years of coursework completed."), "")

    def test_place(self):
        self.assertEqual(pf.place_problem({"title": "IT Intern", "location": "Omaha, NE"}), "")  # summer: anywhere in US
        self.assertTrue(pf.place_problem({"title": "IT Co-op", "location": "Omaha, NE"}))
        self.assertEqual(pf.place_problem({"title": "IT Co-op", "location": "Pittsburgh, PA"}), "")
        self.assertTrue(pf.place_problem({"title": "IT Intern", "location": "Toronto, Canada"}))
        self.assertTrue(pf.place_problem({"title": "Cloud Intern", "location": "Edmonton, AB", "work_mode": "remote"}))

    def test_intern_level_only_from_title(self):  # Affirm "Software Engineer II" 2026-12-08
        f, _ = pf.facts_for({"role": "x"}, {"title": "Software Engineer II - CIAM", "doc": ""})
        self.assertNotIn("level", f)
        f, _ = pf.facts_for({"role": "x"}, {"title": "IT Intern", "doc": ""})
        self.assertEqual(f["level"], "intern")

    def test_subheading_is_not_a_skill(self):
        req, _ = pf.extract("<h3>Requirements</h3><li>Python scripting basics</li><li>Core Competencies:</li>")
        self.assertEqual(req, ["Python scripting basics"])


if __name__ == "__main__":
    unittest.main()


def test_markdown_headers_and_garbled_apostrophes():
    """2026-12-10: Lockheed used '## Basic Qualifications'; AT&T's apostrophe arrived as U+FFFD."""
    doc = "## Basic Qualifications\n\n* Pursuing a degree in Computer Science\n\n## Desired Skills\n\n* Python and SQL scripting\n"
    req, pref = pf.extract(doc)
    assert req == ["Pursuing a degree in Computer Science"] and pref == ["Python and SQL scripting"]
    req, _ = pf.extract("<p><b>What you�ll need:</b></p><ul><li>Current student pursuing a STEM degree</li></ul>")
    assert req == ["Current student pursuing a STEM degree"]


def test_onsite_text_beats_remote_flag():
    page = {"doc": "This is a full-time onsite role performed five days per week.", "remote": True,
            "title": "Cybersecurity Internship"}
    f, _ = pf.facts_for({"role": "Cybersecurity Internship"}, page)
    assert "work_mode" not in f
    f, _ = pf.facts_for({"role": "Cybersecurity Internship"}, {**page, "doc": "Remote eligible."})
    assert f["work_mode"] == "remote"


def test_inline_preferred_inside_required():
    doc = "What you'll need:\n- Current student pursuing a STEM degree\n- Preferred qualifications: Rising senior in cybersecurity\n"
    req, pref = pf.extract(doc)
    assert req == ["Current student pursuing a STEM degree"] and pref == ["Rising senior in cybersecurity"]


def test_indiana_is_not_india():
    """2026-12-13: Elanco (Indianapolis, IN) was rejected as abroad."""
    for loc in ["Indianapolis, IN", "Carmel, Indiana"]:
        assert pf.place_problem({"title": "IT Intern (Summer 2027)", "location": loc}) == "", loc
    assert pf.place_problem({"title": "IT Intern", "location": "Pune, India"})


def test_workday_403_is_unread_not_closed(monkeypatch):
    """2026-12-14: same answer as liveness.py. Only 404 and 410 prove a closed job."""
    url = "https://acme.wd1.myworkdayjobs.com/Careers/job/Remote/IT-Intern_R12345"
    for code, want in ((403, "unread"), (404, "closed"), (410, "closed"), (500, "unread")):
        def call(u, code=code):
            raise RuntimeError(f"Workday HTTP {code}")
        monkeypatch.setattr(pf.wl, "wd_call", call)
        assert pf.read(url)["status"] == want, code


def test_remote_tied_to_another_state():
    job = {"title": "Identity Security Engineer", "work_mode": "remote"}
    for loc, text in (("Headquarters (Austin, Texas, USA); Remote (Texas, USA)", ""),   # SailPoint 2026-12-13
                      ("Remote", "Remote within Wisconsin or in-office in Madison"),
                      ("Remote", "Candidates must reside in one of these states: AZ, CO, FL, OH."),
                      ("Remote - TX", "")):
        assert "remote only" in pf.place_problem(job | {"location": loc}, text), (loc, text)
    for loc, text in (("Remote", "Remote in Maryland, Ohio, West Virginia or Virginia."), ("Remote, United States", ""),
                      ("Remote", "Remote within USA or Canada, able to work in the Pacific time zone"),
                      ("Remote", "Candidates must live in the United States."),
                      ("Remote", "Our office is in Austin, Texas. This role is remote in the US."),
                      ("Remote", "Must be located in Ohio preferred."),
                      ("Danville, VA", "Work Model: Remote (on-site visits required). Managing government ID and ID-enabled services"),
                      ("Remote", "Work remote in or near me or at home."), ("", "")):
        assert pf.place_problem(job | {"location": loc}, text) == "", (loc, text)
    # A summer internship may be anywhere in the US, so a state limit does not reject it.
    assert pf.place_problem({"title": "IT Intern (Summer 2027)", "work_mode": "remote", "location": "Remote (Texas, USA)"}) == ""
    assert pf.place_problem({"title": "IT Co-op", "work_mode": "remote", "location": "Remote (Texas, USA)"})


def test_graduate_degree_only():
    assert pf.dealbreak("Currently pursuing a graduate degree in Computer Science, graduating Spring 2027 or later") == "graduate students only"
    assert pf.dealbreak("Pursuing an undergraduate or graduate degree in Computer Science") == ""
    assert pf.dealbreak("Pursuing a bachelor's or master's degree in IT") == ""
    assert pf.dealbreak("Pursuing a Master's degree or a Bachelor's degree in IT") == ""


def test_years_with_commas_and_html_codes():
    assert pf.dealbreak("4&#43; years of dedicated, hands-on engineering experience in IAM") == "3+ years required"
    for ok in ("In lieu of a degree, 3+ years of demonstrated IT experience will be considered", "4 years of college. Any experience helps.", "4 years of college or equivalent experience",
               "Must be 18 years of age and have customer experience"):
        assert pf.dealbreak(ok) == "", ok


def test_attitude_lines_are_not_requirements():
    req, _ = pf.extract("<h3>Requirements</h3><li>A strong self-starter attitude and drive to succeed.</li>"
                        "<li>A customer-centric mindset, with a focus on delivering value</li>"
                        "<li>Self-starter who knows Python and Splunk</li><li>Motivated to learn cloud security</li>")
    assert req == ["Self-starter who knows Python and Splunk", "Motivated to learn cloud security"]


def test_refused_workday_page_is_checked_against_the_job_list(monkeypatch):
    url = "https://acme.wd1.myworkdayjobs.com/Careers/job/X/IT-Intern_R1"
    row = {"company": "Acme", "role": "IT Intern - Summer 2027", "employer_url": url}

    def site(answer):
        def call(u, body=None):
            if body is None:
                raise RuntimeError("Workday HTTP 403")
            if isinstance(answer, Exception):
                raise answer
            return answer
        monkeypatch.setattr(pf.wl, "wd_call", call)
        return pf.run([dict(row)], {})[0]["result"]
    assert site({"jobPostings": [{"title": "Nurse"}]}) == "closed"
    assert site({"jobPostings": [{"title": "2027 Summer IT Internship"}]}) == "unread"  # still listed: a person reads it
    assert site(RuntimeError("Workday HTTP 422")) == "unread" and site({}) == "unread"


def test_workable_page(monkeypatch):
    feed = {"jobs": [{"shortcode": "ABCDEF1234", "title": "IT Intern", "description": "<p>hi</p>", "city": "Omaha", "country": "United States",
                      "telecommuting": True, "published_on": "2026-12-05"}]}
    monkeypatch.setattr(pf, "_json", lambda u, body=None: (200, feed))
    p = pf.read("https://apply.workable.com/acme/j/ABCDEF1234/")
    assert (p["status"], p["remote"], p["posted"]) == ("ok", True, "2026-12-05")
    assert pf.read("https://apply.workable.com/acme/j/FFFFFF9999/")["status"] == "closed"


def test_masters_program_only():  # USAFacts, 2026-12-14
    assert pf.dealbreak("Currently enrolled in a master\u2019s degree program in public policy, statistics or data science") == "graduate students only"
    assert pf.dealbreak("Currently enrolled in a Master's or Bachelor's program at an accredited US university") == ""
