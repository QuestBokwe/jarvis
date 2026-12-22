"""The seven job systems in ats_adapters.py, read through watchlist.fetch and scan. No network."""
import io
import json
import sys
import urllib.error
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ats_adapters as aa  # noqa: E402
import source_health  # noqa: E402
import watchlist as wl  # noqa: E402

DAY = "2026-12-20"
UUID = "9447bc5f-30f9-4dbe-8531-3d66df1fc1a5"
# system -> (list answer, job page answers by a piece of their address, expected row)
GOOD = {
    "workable": ({"jobs": [{"title": "IT Support Analyst", "shortcode": "ABCDEF1234", "url": "https://apply.workable.com/j/ABCDEF1234",
                            "published_on": DAY, "telecommuting": True, "city": "Dayton", "state": "Ohio", "country": "United States",
                            "description": "<p>Use Splunk</p>"}]}, {},
                 {"url": "https://apply.workable.com/acme/j/ABCDEF1234/", "location": "Dayton, Ohio, United States",
                  "work_mode": "remote", "_text": "Use Splunk"}),
    "smartrecruiters": ({"totalFound": 1, "content": [{"id": "744", "name": "IT Support Analyst", "refNumber": "REF9", "releasedDate": f"{DAY}T21:19:33.419Z",
                                                       "location": {"city": "Dayton", "region": "OH", "country": "us", "hybrid": True}}]}, {},
                        {"url": "https://jobs.smartrecruiters.com/acme/744", "location": "Dayton, OH, US", "work_mode": "hybrid",
                         "req_id": "REF9", "_sr_detail": "https://api.smartrecruiters.com/v1/companies/acme/postings/744"}),
    "bamboohr": ({"meta": {"totalCount": 1}, "result": [{"id": "31", "jobOpeningName": "IT Support Analyst", "isRemote": None, "locationType": "1",
                                                         "location": {"city": "Dayton", "state": "Ohio"}, "atsLocation": {"city": None}}]},
                 {"/careers/31/detail": {"result": {"jobOpening": {"datePosted": DAY, "description": "<p>Use Splunk</p>"}}}},
                 {"url": "https://acme.bamboohr.com/careers/31", "location": "Dayton, Ohio", "work_mode": "remote", "_text": "Use Splunk"}),
    "recruitee": ({"offers": [{"title": "IT Support Analyst", "slug": "it-support", "status": "published", "published_at": f"{DAY} 10:46:21 UTC",
                               "careers_url": "https://acme.recruitee.com/o/it-support", "remote": False, "hybrid": False, "on_site": True,
                               "locations": [{"city": "Dayton", "state": "Ohio", "country": "United States"}, {"name": "HQ"}],
                               "description": "<b>Use</b>", "requirements": "Splunk"}]}, {},
                  {"url": "https://acme.recruitee.com/o/it-support", "location": "Dayton, Ohio, United States; HQ",
                   "work_mode": "onsite", "_text": "Use Splunk"}),
    "rippling": ([{"uuid": UUID, "name": "IT Support Analyst", "url": f"https://ats.rippling.com/acme/jobs/{UUID}", "workLocation": {"label": "Dayton, OH"}},
                  {"uuid": UUID, "name": "IT Support Analyst", "url": f"https://ats.rippling.com/acme/jobs/{UUID}", "workLocation": {"label": "Remote (US)"}}],
                 {f"/jobs/{UUID}": {"uuid": UUID, "createdOn": f"{DAY}T01:02:03Z", "description": {"company": "<p>We</p>", "role": "<p>Use Splunk</p>"}}},
                 {"url": f"https://ats.rippling.com/acme/jobs/{UUID}", "location": "Dayton, OH; Remote (US)", "work_mode": "remote",
                  "_text": "Use Splunk We"}),
    "pinpoint": ({"data": [{"id": "1", "title": "IT Support Analyst", "path": f"/en/postings/{UUID}", "url": f"https://acme.pinpointhq.com/en/postings/{UUID}",
                            "workplace_type": "remote", "location": {"name": "United States"}, "description": "<div>Use</div>",
                            "skills_knowledge_expertise": "Splunk", "job": {"requisition_id": "PIN-0179"}}]},
                 {f"/en/postings/{UUID}": '<script type="application/ld+json">{"@type":"JobPosting","datePosted":"%s"}</script>' % DAY},
                 {"url": f"https://acme.pinpointhq.com/en/postings/{UUID}", "location": "United States", "work_mode": "remote",
                  "req_id": "PIN-0179", "_text": "Use Splunk"}),
    "breezy": ([{"id": "abc", "friendly_id": "abc-it", "name": "IT Support Analyst", "url": "https://acme.breezy.hr/p/abc-it",
                 "published_date": f"{DAY}T10:00:00.000Z", "location": {"city": "Dayton", "state": {"id": "OH", "name": "Ohio"},
                                                                       "country": {"name": "United States"}, "is_remote": True}}], {},
               {"url": "https://acme.breezy.hr/p/abc-it", "location": "Dayton, Ohio, United States", "work_mode": "remote"}),
}
TITLE = {"smartrecruiters": "name", "bamboohr": "jobOpeningName", "rippling": "name", "breezy": "name"}
KEY = {"workable": "jobs", "smartrecruiters": "content", "bamboohr": "result", "recruitee": "offers", "pinpoint": "data"}
ALL = sorted(aa.ADAPTERS)


def items(ats, answer):
    return answer[KEY[ats]] if ats in KEY else answer


def wrap(ats, rows):
    return {KEY[ats]: rows} if ats in KEY else rows


@pytest.fixture
def web(monkeypatch):
    """A pretend internet: web(answer, pages) and the list of addresses asked for."""
    asked = []

    def setup(answer, pages=None):
        def find(url):
            asked.append(url)
            for part, page in (pages or {}).items():
                if part in url:
                    return page
            return answer

        def get(url):
            got = find(url)
            if isinstance(got, Exception):
                raise got
            return json.loads(json.dumps(got))

        def http(url, body=None):
            got = find(url)
            return (got, "") if isinstance(got, int) else (200, got if isinstance(got, str) else "")
        monkeypatch.setattr(wl, "get", get)
        monkeypatch.setattr(wl, "http", http)
        return asked
    return setup


def fetch(ats, slug="acme"):
    return wl.fetch({"company": "Acme", "ats": ats, "slug": slug}, None)


def test_every_system_is_covered():
    assert set(GOOD) == set(ALL) and len(ALL) == 7


@pytest.mark.parametrize("ats", ALL)
def test_good_board(ats, web):
    answer, pages, want = GOOD[ats]
    web(answer, pages)
    rows = fetch(ats)
    assert len(rows) == 1
    base = {"company": "Acme", "role": "IT Support Analyst", "source": "watchlist", "posted_date": DAY, "employer_url": want["url"], "_text": ""}
    assert rows[0] == base | want


@pytest.mark.parametrize("ats", ALL)
def test_empty_board_is_zero_jobs(ats, web):
    web(wrap(ats, []))
    assert fetch(ats) == []


@pytest.mark.parametrize("ats", ALL)
@pytest.mark.parametrize("answer", [None, {}, "text", 7, {"error": "x"}, {"jobs": {}, "content": None, "result": "x", "offers": 1, "data": {}}])
def test_wrong_shape_is_an_error(ats, answer, web):
    web(answer)
    with pytest.raises(aa.BadFeed):
        fetch(ats)


@pytest.mark.parametrize("ats", ALL)
@pytest.mark.parametrize("code", [404, 429, 500])
def test_http_errors_are_reported(ats, code, monkeypatch):
    def refuse(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, code, "no", {}, io.BytesIO(b""))
    monkeypatch.setattr(wl.urllib.request, "urlopen", refuse)
    with pytest.raises(urllib.error.HTTPError) as ex:
        fetch(ats)
    assert source_health.why(ex.value) == f"HTTP {code}"


@pytest.mark.parametrize("ats", ALL)
def test_malformed_json_is_reported(ats, monkeypatch):
    monkeypatch.setattr(wl.urllib.request, "urlopen", lambda req, timeout=None: io.BytesIO(b"<html>login</html>"))
    with pytest.raises(ValueError):
        fetch(ats)


@pytest.mark.parametrize("ats", ALL)
def test_bad_records_do_not_drop_the_rest(ats, web):
    answer, pages, _ = GOOD[ats]
    title = TITLE.get(ats, "title")
    bad = [None, 5, [], {}, {title: None}, {title: ["x"]}, {title: "Senior Security Engineer"}]
    web(wrap(ats, bad + items(ats, answer)), pages)
    assert [r["role"] for r in fetch(ats)] == ["IT Support Analyst"]
    web(wrap(ats, [{"other": 1}, None]))  # not one readable record: the feed changed
    with pytest.raises(aa.BadFeed):
        fetch(ats)


@pytest.mark.parametrize("ats", ALL)
def test_missing_or_odd_fields_stay_empty(ats, web):
    title = TITLE.get(ats, "title")
    odd = {k: 7.5 for k in ("location", "locations", "workLocation", "atsLocation", "url", "careers_url", "path", "job", "slug")}
    web(wrap(ats, [{title: "IT Analyst"}, {title: "Help Desk"} | odd]))
    for r in fetch(ats):
        assert (r["posted_date"], r["work_mode"]) == ("", "")
        assert r["url"] == r["employer_url"] == ""
        assert r["location"] in ("", "7.5")


@pytest.mark.parametrize("ats", ALL)
def test_board_name_cannot_lead_to_another_site(ats, web):
    asked = web([])
    for slug in ("", None, "evil.com/x", "evil.com#", "a/../b", "a@evil.com", "a?x=1", "a\\b", "a b", "a\n", "-a", "..", "a:80"):
        with pytest.raises(aa.BadFeed):
            fetch(ats, slug)
    if aa.ADAPTERS[ats][1] is aa.HOST_SLUG:
        for slug in ("evil.com", "a.b", "a%2eb", "a-", "a" * 64):
            with pytest.raises(aa.BadFeed):
                fetch(ats, slug)
    assert asked == []


@pytest.mark.parametrize("ats,field,want", [
    ("recruitee", "careers_url", "https://acme.recruitee.com/o/it-support"), ("rippling", "url", f"https://ats.rippling.com/acme/jobs/{UUID}"),
    ("pinpoint", "url", f"https://acme.pinpointhq.com/en/postings/{UUID}"), ("breezy", "url", "https://acme.breezy.hr/p/abc-it")])
def test_bad_link_is_replaced_by_the_boards_own(ats, field, want, web):
    answer, pages, _ = GOOD[ats]
    for link in ("javascript:alert(1)", "//evil.com/x", "ftp://a.com/x", "https://user@evil.com/", "https://a.com/\u202ex", 5):
        web(wrap(ats, [items(ats, answer)[0] | {field: link}]), pages)
        assert fetch(ats)[0]["url"] == want


def test_values():
    assert [aa.day(v) for v in (f"{DAY}T10:00:00Z", 1766188800, 1766188800000)] == [DAY, "2025-12-20", "2025-12-20"]
    assert not any(aa.day(v) for v in (None, "", "yesterday", "2026-13-45", "2026-02-30", 0, -5, 1e30, float("nan"), True, [], {}))
    assert aa.clean("<b>IT</b>\u200b \u202eIntern\x1b[31m &amp;amp; Co\n") == "IT Intern [31m & Co"
    assert aa.clean({"a": 1}) == aa.clean(None) == aa.clean(True) == ""
    assert aa._mode(text="This is not remote") == "" and aa._mode("yes") == ""


def test_smartrecruiters_pages_stop(web, monkeypatch):
    def page(first, n, total):
        return {"totalFound": total, "content": [{"id": str(i), "name": "IT Analyst"} for i in range(first, first + n)]}
    asked = web(None, {"offset=0": page(0, 100, 150), "offset=100": page(100, 50, 150)})
    assert len(fetch("smartrecruiters")) == 150 and len(asked) == 2 and "country=us" in asked[0]
    asked.clear()
    web(page(0, 100, 99999))  # the same page again and again
    assert len(fetch("smartrecruiters")) == 100 and len(asked) == 2
    asked.clear()
    web(None, {f"offset={o}": page(o, 100, 99999) for o in range(900, -1, -100)})
    assert len(fetch("smartrecruiters")) == aa.SR_MAX and len(asked) == 5
    web(None, {"offset=0": page(0, 100, 150), "offset=100": RuntimeError("HTTP 500")})  # half a board is a failure, as before
    with pytest.raises(RuntimeError):
        fetch("smartrecruiters")


def bamboo(n, title="IT Analyst"):
    return {"result": [{"id": str(i), "jobOpeningName": title} for i in range(1, n + 1)]}


def test_job_pages_are_capped_newest_first_and_only_for_likely_titles(web):
    detail = {"result": {"jobOpening": {"datePosted": DAY}}}
    asked = web(bamboo(40), {"/detail": detail})
    rows = fetch("bamboohr")
    assert len(rows) == 40 and sum(bool(r["posted_date"]) for r in rows) == aa.DETAIL_MAX == len(asked) - 1
    assert "/40/detail" in asked[1]
    asked.clear()
    web(bamboo(3, "Registered Nurse"), {"/detail": detail})
    assert len(fetch("bamboohr")) == 3 and len(asked) == 1


def test_refused_job_pages_are_a_failure_one_dead_page_is_not(web):
    asked = web(bamboo(20), {"/detail": RuntimeError("HTTP 429")})
    with pytest.raises(RuntimeError, match="429"):
        fetch("bamboohr")
    assert len(asked) == 1 + aa.DETAIL_FAILS
    web(bamboo(2), {"/2/detail": RuntimeError("HTTP 404"), "/1/detail": {"result": {"jobOpening": {"datePosted": DAY}}}})
    assert [r["posted_date"] for r in fetch("bamboohr")] == [DAY, ""]


def test_pinpoint_page_is_only_opened_on_its_own_site(web):
    answer, pages, _ = GOOD["pinpoint"]
    for path in ("//evil.com/x", "/../x", "/a?b", "@evil.com/", None):
        asked = web({"data": [answer["data"][0] | {"path": path}]}, pages)
        asked.clear()
        assert fetch("pinpoint")[0]["posted_date"] == "" and len(asked) == 1
    web(answer, {"/en/postings/": 503})
    with pytest.raises(RuntimeError, match="503"):
        fetch("pinpoint")
    web(answer, {"/en/postings/": "<html>no data</html>"})  # no date on the page: empty, never a guess
    assert fetch("pinpoint")[0]["posted_date"] == ""


def test_scan_uses_the_boards_and_records_failures(web, monkeypatch):
    emps = [{"company": f"Co {a}", "ats": a, "slug": "acme"} for a in ALL] + [{"company": "Bad", "ats": "breezy", "slug": "a.b"}]
    pages = {"/careers/list": GOOD["bamboohr"][0], "/api/offers/": GOOD["recruitee"][0], "/postings.json": GOOD["pinpoint"][0],
             "widget/accounts": GOOD["workable"][0], "breezy.hr/json": RuntimeError("HTTP 500"),
             "postings/744": {"jobAd": {"sections": {"a": {"text": "Use Splunk"}}}}, "country=us": GOOD["smartrecruiters"][0]}
    pages |= {k: v for a in ALL for k, v in GOOD[a][1].items()}
    web(GOOD["rippling"][0], pages)
    monkeypatch.setenv("JARVIS_TODAY", "2026-12-22")
    monkeypatch.setattr(wl, "FILE", mock.MagicMock(read_text=lambda **k: json.dumps({"employers": emps})))
    monkeypatch.setattr(wl.js, "fit", lambda *a: True)
    monkeypatch.setattr(wl.js, "screen", lambda f: (f, 0, []))
    monkeypatch.setattr(wl.js, "classify", lambda t, k: {"pass": k, "dup": 0, "stale": 0})
    logged = []
    monkeypatch.setattr(source_health, "record", logged.extend)
    hits, st = wl.scan(days=7, words=[])
    assert sorted(h["company"] for h in hits) == sorted(f"Co {a}" for a in ALL if a != "breezy")
    assert next(h for h in hits if h["company"] == "Co smartrecruiters")["_text"].strip() == "Use Splunk"
    assert sorted(st["errors"]) == ["Bad: BadFeed", "Co breezy: HTTP 500"]
    assert {(e["source"], e["count"], bool(e["error"])) for e in logged} == \
        {(f"board:{a}", 1, False) for a in ALL if a != "breezy"} | {("board:breezy", 0, True)}


def test_command_line(web, capsys):
    web(GOOD["breezy"][0])
    assert aa.main(["breezy", "acme"]) == 0 and "1 jobs." in capsys.readouterr().out
    web({})
    assert aa.main(["breezy", "acme"]) == 1 and "Could not read" in capsys.readouterr().out
    assert aa.main(["nope", "acme"]) == 1
