"""The dashboard records only what the user presses, only answers this PC, and never runs posting text (2026-12-14)."""
import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import answers  # noqa: E402
import applied  # noqa: E402
import dashboard  # noqa: E402
import quick  # noqa: E402
import rejects  # noqa: E402
import runlog  # noqa: E402
import source_health  # noqa: E402
import tracker  # noqa: E402

EVIL = "<script>alert(1)</script>"


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(applied, "APPS", tmp_path / "data" / "applications")
    monkeypatch.setattr(tracker, "DB", tmp_path / "t.db")
    monkeypatch.setattr(tracker, "FILE", tmp_path / "t.csv")
    monkeypatch.setattr(tracker, "today", lambda: date(2026, 12, 14))
    monkeypatch.setattr(runlog, "DB", tmp_path / "runs.db")
    monkeypatch.setattr(rejects, "FILE", tmp_path / "rej.json")
    monkeypatch.setattr(dashboard, "SCORES", tmp_path / "scores")
    monkeypatch.setattr(quick, "UNDO", tmp_path / "undo.json")
    monkeypatch.setattr(quick, "FRESH", tmp_path / "fresh.json")
    monkeypatch.setattr(applied, "ROOT", tmp_path)
    dashboard._flash.clear()
    (tmp_path / "scores").mkdir()
    (tmp_path / "scores" / "a-1.md").write_text(
        f"# Score\n```\n79/100\n  role_match       10/10  {EVIL}\n  skills_match     44/55  ok\n"
        f"  missing preferred (never rejects): {EVIL}\n```\nFacts used\n  level_fit 1/20 no\n", encoding="utf-8")
    rows = [("a-1", "<b>Acme", "90", "$20/hr", "2026-12-13", ""), ("b-1", "Beta", "72", "$8,000/month", "2026-11-01", ""),
            ("c-1", "Core", "85", "", "2026-12-01", "2026-12-20")]
    for i, *_ in rows:
        d = applied.APPS / "internships" / i
        d.mkdir(parents=True)
        (d / "job.md").write_text(f"# x\n\nTracker id: {i}\n\n{EVIL}", encoding="utf-8")
        (d / "answers.md").write_text(f"# t\n- SQL: OWNER TO ANSWER\n- Why: {EVIL}\n", encoding="utf-8")
        (d / "cover_letter.md").write_text(f"**bold** {EVIL}\n- one\n", encoding="utf-8")
        (d / "apply-state.json").write_text(json.dumps({"status": "blocked", "page": 2, "page_title": EVIL, "filled": [1],
                                                        "halts": [{"field": EVIL, "reason": "x"}]}), encoding="utf-8")
        (d / "resume.pdf").write_bytes(b"%PDF-1.4")
        (d / ".env").write_text("SECRET")
    (tmp_path / "data" / "profile.json").write_text("SECRET")
    tracker._write_db([{"id": i, "company": c, "role": "IT Intern", "status": "prepared", "fit_score": s, "pay": p, "notes": EVIL,
                        "posted_date": d, "deadline": dl, "employer_url": "javascript:alert(1)"} for i, c, s, p, d, dl in rows])
    tracker.export()
    rejects.FILE.write_text(json.dumps([{"company": EVIL, "role": "r", "url": 'https://x/"$(calc)', "reason": "auto: x",
                                         "quote": EVIL, "date": "2026-12-14"}]), encoding="utf-8")
    source_health.record([{"source": "board:lever", "name": EVIL, "count": 0, "error": "HTTP 404"}])
    quick.save_fresh([{"company": EVIL, "role": "r", "url": "javascript:alert(2)", "posted_date": "2026-12-14"},
                      {"company": "Newco", "role": "SOC Intern", "url": "https://n/1", "posted_date": "2026-12-14"}])
    rid = runlog.start("scheduled:scout", "x")
    runlog.finish(rid, "error", result=EVIL, error="success")
    return TestClient(dashboard.app, base_url="http://127.0.0.1")


PAGES = ("/", "/queue", "/queue?show=strong&sort=pay", "/board", "/results", "/questions", "/cleanup", "/status", "/job/a-1", "/compare?id=a-1&id=b-1&id=zz", "/compare", "/rejects", f"/rejects?q={EVIL}",
         "/sources", "/activity")


def test_pages_escape_everything(web):
    for u in PAGES:
        r = web.get(u)
        assert r.status_code == 200, u
        low = r.text.lower()
        assert set(re.findall(r"<script[^>]*>", low)) <= {'<script src="/static/dashboard.js" defer>'}, u
        assert "alert(" not in re.sub(r"&lt;.*?&gt;alert\(.*?&gt;", "", low), u
        assert "<b>acme" not in low and "javascript:" not in low, u
        assert "default-src 'none'" in r.headers["content-security-policy"] and "script-src 'self';" in r.headers["content-security-policy"] and "broke:" not in r.text, u
    assert "&lt;script&gt;" in web.get("/job/a-1").text


def test_queue_order_filter_and_sort(web):
    def order(u):
        t = web.get(u).text
        return [i for _, i in sorted((t.find(f'value="{i}"'), i) for i in ("a-1", "b-1", "c-1")) if f'value="{i}"' in t]
    assert order("/queue") == ["c-1", "a-1", "b-1"]  # a deadline inside 14 days goes first
    assert order("/queue?sort=pay") == ["b-1", "a-1", "c-1"] and order("/queue?sort=score") == ["a-1", "c-1", "b-1"]
    assert order("/queue?show=due") == ["c-1"] and order("/queue?show=aging") == ["b-1"] and order("/queue?show=strong&sort=old") == ["c-1", "a-1"]
    assert order("/queue?show=nonsense&sort=nonsense") == ["c-1", "a-1", "b-1"]
    home = web.get("/queue").text
    assert home.count("Submit this one next") == 1 and "6 days left" in home and "Remote" not in home


def test_job_page_shows_score_progress_and_saved_answers(web):
    t = web.get("/job/a-1").text
    assert "44 of 55" in t and "1 of 20" not in t and "Form progress" in t and 'name=topic value="sql"' in t
    answers.add("sql", "Yes, in class")
    t = web.get("/job/a-1").text
    assert "Yes, in class" in t and 'name=topic value="sql"' not in t


def test_compare_marks_the_best(web):
    t = web.get("/compare?id=a-1&id=b-1").text
    assert "$8,000/month <b class=small>(best)" in t and "Pick at least two" in web.get("/compare?id=a-1").text


def test_undo_command_is_only_shown_for_a_plain_link(web):
    assert "restore" not in web.get("/rejects").text  # this link could smuggle a command into the terminal


def test_failed_run_shows_the_real_reason(web):
    assert dashboard.run_error("error", "success", "API Error: no network") == "API Error: no network"
    assert "Broken: " not in web.get("/sources").text and "Failed last time: 1" in web.get("/sources").text


def test_only_packet_files_are_served(web):
    assert web.get("/file/a-1/resume.pdf").status_code == 200
    for u in ("/file/a-1/.env", "/file/a-1/job.md", "/file/a-1/..%2f..%2f..%2fprofile.json", "/file/nope/resume.pdf",
              "/file/..%2f..%2f/profile.json", "/job/..%2f..", "/docs", "/openapi.json"):
        assert web.get(u).status_code == 404, u


def press(web, action, token=None, headers=None, **f):
    data = f | {"token": dashboard.TOKEN if token is None else token}
    return web.post(f"/do/{action}", data=data, headers=headers or {}, follow_redirects=False)


def row(i):
    return next(r for r in tracker.load() if r["id"] == i)


def test_this_pc_only(web):
    assert web.get("/", headers={"host": "evil.example"}).status_code == 400
    assert web.post("/").status_code == 405 and web.delete("/job/a-1").status_code == 405


def test_sent_then_undo(web):
    r = press(web, "applied", id="a-1", back="/")
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert row("a-1")["status"] == "applied" and row("a-1")["date_applied"] == "2026-12-14"
    t = web.get("/").text
    assert "Recorded as applied" in t and "/do/undo" in t and "Recorded as applied" not in web.get("/").text  # shown once
    press(web, "undo", id="a-1")
    assert row("a-1")["status"] == "prepared" and row("a-1")["date_applied"] == "" and applied.find("a-1").parent.name == "internships"


def test_old_row_gets_no_made_up_date(web):
    press(web, "sent-earlier", id="b-1")
    assert row("b-1")["status"] == "applied" and row("b-1")["date_applied"] == ""


def test_outcome_and_undo(web):
    assert "not marked applied" in quick.outcome("a-1", "interview")[0] and "do not know" in quick.outcome("a-1", "prepared")[0]
    press(web, "applied", id="a-1")
    press(web, "outcome", id="a-1", status="rejected")
    assert row("a-1")["status"] == "rejected" and row("a-1")["last_contact"] == "2026-12-14" and applied.find("a-1").parent.name == "archived"
    press(web, "undo", id="a-1")
    assert row("a-1")["status"] == "applied" and row("a-1")["last_contact"] == "" and applied.find("a-1").parent.name == "applied"


def test_another_website_cannot_press_buttons(web):
    for kw in ({"token": "wrong"}, {"token": ""}):
        assert press(web, "applied", id="a-1", **kw).status_code == 303
        assert "nothing was saved" in web.get("/").text
    for h in ({"origin": "https://evil.example"}, {"origin": "null"}, {"sec-fetch-site": "cross-site"}):
        assert press(web, "applied", headers=h, id="a-1").status_code == 403
    assert web.get("/do/applied?id=a-1").status_code == 405 and press(web, "nonsense").status_code == 404
    assert row("a-1")["status"] == "prepared"
    ok = {"origin": f"http://127.0.0.1:{dashboard.PORT}", "sec-fetch-site": "same-origin"}
    assert press(web, "applied", headers=ok, id="a-1").status_code == 303 and row("a-1")["status"] == "applied"


def test_back_never_leaves_this_site(web):
    for bad in ("https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)"):
        assert press(web, "undo", id="zz", back=bad).headers["location"] == "/"
    assert press(web, "undo", id="zz", back="/job/a-1").headers["location"] == "/job/a-1"


def test_answer_hide_and_score(web, monkeypatch):
    import taskq
    monkeypatch.setattr(taskq, "add", lambda prompt, src, timeout_s: queued.append(prompt) or 7)
    queued = []
    press(web, "answer", topic="sql", text="Yes, in class")
    assert answers.load()["sql"]["answer"] == "Yes, in class"
    press(web, "answer", topic="sql", text="my ssn is 123-45-6789")
    assert answers.load()["sql"]["answer"] == "Yes, in class"
    new = next(k for k, c in quick._fresh()["items"].items() if c["company"] == "Newco")
    evil = next(k for k, c in quick._fresh()["items"].items() if c["company"] == EVIL)
    assert "Newco" in web.get("/").text
    press(web, "score", key=evil)
    assert "script" not in queued[0] and evil in queued[0]
    press(web, "hide", key=new)
    assert "not show it again" in web.get("/board").text
    assert "Newco" not in web.get("/").text


def test_results_count_people_not_auto_replies(web):
    for i, st in (("a-1", "confirmed"), ("b-1", "rejected")):
        press(web, "applied", id=i)
        tracker.main(["update", i, f"status={st}"])
    t = web.get("/results").text
    assert "2 applications sent" in t and "1 (50%)" in t and "0 (0%)" in t and "Week of 2026-12-14: 2 sent" in t


def test_idle_stop_ignores_the_pages_own_refresh(web):
    dashboard._seen[0] = 0
    web.get("/status")
    assert dashboard._seen[0] == 0
    web.get("/")
    assert dashboard._seen[0] > 0
