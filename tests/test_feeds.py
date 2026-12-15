"""Small job boards: feed formats, place, stale employer dates, hunt days (2026-12-14). No network."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import feeds  # noqa: E402
import github_lists as gl  # noqa: E402
import jobkey  # noqa: E402
import run_task  # noqa: E402

AT = ("<item> <title>SOC Analyst I at Acme &amp; Co</title> <link>https://infosecjobs.io/jobs/a-1</link>"
      "<pubDate>Sun, 13 Dec 2026 21:08:46 GMT</pubDate> <description>Location: Seattle, WA. Posted pay: $1.</description> </item>")


def test_feed_formats():
    j, = feeds.rss("x", AT, "at")
    assert (j["company"], j["role"], j["location"], j["posted_date"]) == ("Acme & Co", "SOC Analyst I", "Seattle, WA", "2026-12-13")
    assert j["work_mode"] == "" and feeds.rss("x", AT, "at-remote")[0]["work_mode"] == "remote"
    col = ("<item><title>University of X: Help Desk Specialist</title><description><![CDATA[Great <b>job</b> Morgantown, West Virginia]]></description>"
           "<link>https://careers.insidehighered.com/job/1/?a=1&amp;b=2</link><pubDate>Wed, 18 Nov 2026 05:00:00 -0500</pubDate></item>")
    j, = feeds.rss("x", col, "colon")
    assert j["role"] == "Help Desk Specialist" and j["url"].endswith("a=1&b=2") and "Morgantown" in j["location"]
    wwr = "<item><title>Ig: Help Desk</title><region>{}</region><link>https://w/1</link><pubDate>Wed, 18 Nov 2026 05:00:00 +0000</pubDate></item>"
    assert len(feeds.rss("x", wwr.format("Anywhere in the World"), "wwr")) == 1 and feeds.rss("x", wwr.format("Europe Only"), "wwr") == []
    him = '{"jobs":[{"title":"SOC Analyst","companyName":"A","applicationLink":"https://h/1","pubDate":1797000000,"locationRestrictions":["%s"]}]}'
    assert feeds.api("x", him % "United States", "himalayas")[0]["posted_date"].startswith("2026-12") and feeds.api("x", him % "India", "himalayas") == []


def test_bad_items_are_dropped():
    for bad in (AT.replace("https://infosecjobs.io/jobs/a-1", "javascript:alert(1)"), AT.replace(" at Acme &amp; Co", ""), "<item></item>", "junk"):
        assert feeds.rss("x", bad, "at") == []
    assert feeds.day("not a date") == "" and feeds.day(None) == ""


def test_boards_are_never_taken_for_the_employer():
    for u in ("https://careers.insidehighered.com/job/1", "https://jobs.chronicle.com/job/1", "https://infosecjobs.io/jobs/x"):
        assert jobkey.source_kind(u) == "aggregator"


def test_month_day_dates_in_lists():
    from datetime import datetime, timezone
    f = lambda v, t: datetime.fromtimestamp(gl._age_epoch(v, t), timezone.utc).date()  # noqa: E731
    assert f("Dec 7", date(2026, 12, 14)) == date(2026, 12, 7) and f("Dec 30", date(2027, 1, 2)) == date(2026, 12, 30)


def test_hunt_runs_once_on_hunt_days_only(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(run_task, "ROOT", tmp_path)
    monkeypatch.setattr(run_task.jarvis_run, "run", lambda p, **k: calls.append(p) or {"status": "ok"})

    class Day(date):
        now = date(2026, 12, 15)

        @classmethod
        def today(cls):
            return cls.now
    monkeypatch.setattr(run_task, "date", Day)
    run_task.hunt("scout")
    assert calls == []
    Day.now = date(2026, 12, 17)
    run_task.hunt("scout")
    (tmp_path / "data" / "scout_runs").mkdir(parents=True)
    (tmp_path / "data" / "scout_runs" / f"{run_task.TODAY}-hunt-1.txt").write_text("x")
    run_task.hunt("scout")
    assert len(calls) == 1 and "board-hunt" in calls[0]
