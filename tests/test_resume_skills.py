"""Skills are read from any resume layout (2026-12-15: a plain skills list was read as zero skills, so
every business job failed the skill check, and web searches said "security" for everyone)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import field  # noqa: E402
import jobspy_scout as js  # noqa: E402
import resume_skills as rs  # noqa: E402
import scout_queries as sq  # noqa: E402

PLAIN = """Alex Morgan
# EXPERIENCE
- Balance register transactions and follow cash-handling procedures.
# SKILLS
Microsoft Excel, PowerPoint, and Word; data organization; customer service; scheduling;
teamwork

## ADDITIONAL SKILLS
<!-- Skills you approved with the skill-finder. Proof for each: data/skills_evidence.md -->
- Cash handling
- Point-of-sale systems (Square)
- Store opening and closing
- Accounting (coursework)
"""
LABELED = """# SKILLS
- Security: Microsoft Entra ID (Azure AD), Conditional Access and MFA, Splunk
- Languages: Python, SQL
CompTIA Security+
"""


def test_plain_list_and_added_skills():
    t = rs.terms(PLAIN)
    for want in ("microsoft excel", "excel", "powerpoint", "word", "customer service", "scheduling", "teamwork",
                 "cash handling", "point-of-sale systems", "square", "store opening and closing", "accounting"):
        assert want in t, want
    for junk in ("closing", "and word", "coursework", "data/skills_evidence.md -->", "balance register transactions"):
        assert junk not in t, junk
    assert js.resume_terms(PLAIN) == [x for x in t if x not in js.VAGUE_TERMS]


def test_labeled_layout_still_works():
    t = rs.terms(LABELED)
    for want in ("microsoft entra id", "entra id", "azure ad", "conditional access", "mfa", "splunk", "python", "sql", "security+"):
        assert want in t, want
    assert rs.top(LABELED, 3) == ["Security+", "Microsoft Entra ID", "Python"]  # first of each group


def test_word_style_hash_lines():
    text = "# SKILLS\n# Identity and Access: Microsoft Entra ID (Azure AD), RBAC\n# Tools and Cloud: Wireshark, AWS (EC2, S3)\n\n# EDUCATION\n# Some School"
    t = rs.terms(text)
    for want in ("microsoft entra id", "azure ad", "rbac", "wireshark", "aws", "ec2", "s3"):
        assert want in t, want
    assert "some school" not in t


def test_top_skips_coursework_and_keeps_order():
    assert rs.top(PLAIN, 4) == ["Microsoft Excel", "PowerPoint", "Word", "data organization"]


def test_business_job_now_passes_the_skill_check():
    text = "We use Excel and Outlook daily. Strong customer service and scheduling skills. Cash handling a plus."
    assert js.fit("Operations Coordinator", text, rs.terms(PLAIN))


def test_searches_use_the_users_field(monkeypatch):
    monkeypatch.setattr(field, "load", lambda path=None: {"track_words": ["operations", "logistics"]})
    assert sq.field_word() == "operations"
    monkeypatch.setattr(field, "load", lambda path=None: {})
    assert sq.field_word() == "security"  # the default setup
