"""What a brand-new user runs into: backup, sample profile, empty lists, job boards that are all down (2026-12-18)."""
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import backup  # noqa: E402
import field  # noqa: E402
import jarvis_cli as cli  # noqa: E402
import onboard_merge  # noqa: E402
import preflight  # noqa: E402
import resume_intake as ri  # noqa: E402
import run_task  # noqa: E402
import source_health  # noqa: E402
from test_memory_and_locks import scan  # noqa: E402,F401
from test_ops import small  # noqa: E402,F401

RESUME = """# Jordan Sample
Martinsburg, WV | jordan@example.com | 304-555-0100 | github.com/jordansample

## EXPERIENCE
Data Intern, Example Labs, 2026. Built an application and wrote automated tests for it in Python with pytest.
## EDUCATION
B.S. Cybersecurity, Example State University, expected May 2028
"""


# ---------- backup ----------
def test_new_user_backup_passes_without_databases(small):  # noqa: F811
    for rel in backup.DBS[1:]:
        (small / rel).unlink()
    assert backup.verify(backup.make()[0])[0] == []


def test_database_that_vanished_is_still_reported(small):  # noqa: F811
    first = backup.make("one")[0]
    assert backup.verify(first)[0] == []
    (small / "data" / "tracker.db").unlink()
    assert backup.verify(backup.make("two")[0])[0] == ["data/tracker.db is missing"]


# ---------- profile ----------
def setup_user(tmp_path, text=RESUME):
    src, data = tmp_path / "r.md", tmp_path / "data"
    src.write_text(text, encoding="utf-8")
    ri.intake(src, data=data)
    return data, json.loads((data / "profile.json").read_text(encoding="utf-8"))


def test_setup_uses_the_resume_not_the_sample_person(tmp_path):
    data, p = setup_user(tmp_path)
    assert p["name"] == "Jordan Sample" and p["contact"]["email"] == "jordan@example.com"
    assert p["contact"]["phone"] == "304-555-0100" and p["contact"]["github"] == "github.com/jordansample"
    text = json.dumps(p)
    for fake in ("Jane", "jane", "555-000-0000", "Anytown", "May 2028"):
        assert fake not in text, fake
    left = field.sample_left(data)
    assert len(left) == 1 and "jarvis onboard" in left[0]  # only the titles wait for onboarding


def test_unclear_name_is_asked_for_never_guessed(tmp_path):
    for top in ("# Professional Summary", "# Senior Analyst, 10+ years", "# RESUME"):
        assert ri.contact(top + "\nmore text")["name"] == "", top
    assert ri.contact("JORDAN O'NEIL\nx")["name"] == "Jordan O'Neil"
    data, p = setup_user(tmp_path, RESUME.replace("# Jordan Sample", "# Professional Summary"))
    assert p["name"] == ri.ASK and any("name is missing" in x for x in field.sample_left(data))


def test_onboarding_clears_the_last_warning(tmp_path):
    data, _ = setup_user(tmp_path)
    onboard_merge.apply({"target_roles": ["Data Intern"], "target_jobs": ["Data Analyst"], "field": {}, "aliases": {},
                         "employers": []}, data)
    assert field.sample_left(data) == []
    assert "_setup_note" not in (data / "profile.json").read_text(encoding="utf-8")


def test_find_and_check_stop_on_the_sample_person(tmp_path, monkeypatch, capsys):
    (tmp_path / "data").mkdir()
    sample = (ROOT / "examples" / "data" / "profile.json").read_text(encoding="utf-8")
    (tmp_path / "data" / "profile.json").write_text(sample, encoding="utf-8")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setenv("JARVIS_AGENTS", "1")
    ran = []
    monkeypatch.setattr(cli, "script", lambda *a: ran.append(a) or 0)
    assert cli.main(["find"]) == 1 and not ran
    assert "Jane Doe" in capsys.readouterr().out
    real = json.loads(sample) | {"name": "Real Person", "contact": {"email": "me@real.example"}}  # set up before today
    (tmp_path / "data" / "profile.json").write_text(json.dumps(real), encoding="utf-8")
    assert cli.main(["find"]) == 0 and ran
    monkeypatch.setattr(field, "sample_left", lambda d: ["the name is the example"])
    assert any(lv == "WARN" and "not yours yet" in d for lv, _, d in preflight.run_checks())


def test_check_before_setup_says_what_to_run(tmp_path, monkeypatch):
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    monkeypatch.setattr(preflight, "_hook", lambda payload: 0)
    rows = [(lv, d) for lv, name, d in preflight.run_checks() if name == "data folder"]
    assert rows == [("FAIL", "not created yet. Put your resume in my-resume/ and run: jarvis setup")]
    assert not (tmp_path / "data").exists()


def test_check_counts_open_answers_in_plain_english(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    monkeypatch.setattr(preflight, "_hook", lambda payload: 0)
    tail = " Packets will mark those questions OWNER TO ANSWER."
    for answers, want in (
            ({"salary_floor_usd": None, "_note": None, "_old": {"x": None}}, "1 answer still null (salary_floor_usd)." + tail),
            ({"a": None, "knockout_answers": {"gpa": None, "_note": None, "ok": "yes"}}, "2 answers still null (a, gpa)." + tail),
            ({k: None for k in "abcde"}, "5 answers still null (a, b, c, d, e)." + tail),
            ({k: None for k in "abcdef"}, "6 answers still null (a, b, c, d, e, ...)." + tail)):
        (tmp_path / "data" / "profile.json").write_text(json.dumps(answers), encoding="utf-8")
        assert want in [d for _, name, d in preflight.run_checks() if name == "profile.json"], want


def test_check_tells_a_missing_profile_from_a_broken_one(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    monkeypatch.setattr(preflight, "_hook", lambda payload: 0)

    def said():
        return [(lv, d) for lv, name, d in preflight.run_checks() if name == "profile.json"]
    assert ("WARN", "missing") in said()
    (tmp_path / "data" / "profile.json").write_text("{not json", encoding="utf-8")
    assert ("WARN", "unreadable: not valid JSON") in said()


# ---------- boards down ----------
def test_outage_speaks_up_only_for_many_boards():
    t = datetime.now()
    ok = [{"source": "board:lever", "name": f"ok{i}", "count": 1, "error": ""} for i in range(9)]
    down = [{"source": "board:lever", "name": f"down{i}", "count": 0, "error": "timeout"} for i in range(3)]
    source_health.record(down, now=t - timedelta(hours=5))  # an earlier scan does not count
    source_health.record(ok + down[:1])
    assert source_health.outage(t - timedelta(minutes=1)) == ""
    source_health.record(down)
    assert "3 of 12" in source_health.outage(t - timedelta(minutes=1))


def test_report_says_when_every_board_was_down(scan, monkeypatch):  # noqa: F811
    import notify
    sent = []
    monkeypatch.setattr(notify, "send", lambda text, *a: sent.append(text))
    report = run_task.ROOT / run_task.TASKS["scout"][1]
    report.parent.mkdir(parents=True)
    report.write_text("# Scan", encoding="utf-8")

    def searches():
        source_health.record([{"source": "board:lever", "name": "A", "count": 0, "error": "URLError"}])
        return ["workday"]
    monkeypatch.setattr(run_task, "prefetch", searches)
    run_task.main("scout")
    assert "SEARCH STOPPED EARLY: workday" in sent[0] and "JOB BOARDS DOWN: 1 of 1" in sent[0] and "# Scan" in sent[0]


# ---------- empty lists, leftovers ----------
def test_empty_lists_say_so(tmp_path):
    (tmp_path / "scripts").mkdir()
    for f in (ROOT / "scripts").glob("*.py"):
        (tmp_path / "scripts" / f.name).write_bytes(f.read_bytes())

    def said(*a):
        return subprocess.run([sys.executable, str(tmp_path / "scripts" / a[0]), *a[1:]], capture_output=True, text=True).stdout
    assert "no jobs tracked yet" in said("tracker.py", "list")
    assert "Nothing new yet" in said("notify.py", "--show")


def test_memory_numbers_in_the_docs_match_the_code():
    for f in ("README.md", "docs/USER_GUIDE.md", "examples/data/profile.json"):
        text = (ROOT / f).read_text(encoding="utf-8")
        assert f"{run_task.GB_PER_AGENT} GB each" in text and "0.5 GB each" not in text, f
