"""ats_dataset.py: the allowlist, the size cap, redirects, and reading saved files. No network."""
import io
import json
import re
import sys
import urllib.error
from email.message import Message
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ats_dataset as ds  # noqa: E402

S = "https://storage.stapply.ai/jobs/v1"
RAW = f"https://raw.githubusercontent.com/{ds.REPO}/main/data"
MANIFEST = {"all": {"csv": f"{S}/all.csv"}, "by_ats": {
    "apple": {"csv": f"{S}/apple/jobs.csv", "parquet": f"{S}/apple/jobs.parquet", "rows": 2, "size_bytes": 900},
    "meta": {"csv": f"{S}/meta/jobs.csv", "rows": 1, "size_bytes": 500}}}
HEAD = "company,title,location,url,posted_at,is_remote,ats_type,requisition_id\n"
ROW = 'Apple,"IT Intern, Summer",Dayton,https://a.com/{},2026-12-20T01:00:00Z,True,apple,R{}\n'
LISTING = [{"name": "README.md", "download_url": f"{RAW}/README.md", "size": 1},
           {"name": "lever_companies.json", "download_url": f"{RAW}/lever_companies.json", "size": 30},
           {"name": "locations.json", "download_url": f"{RAW}/locations.json", "size": 29386517}, {"name": "trends", "download_url": None}]


class Reply(io.BytesIO):
    def __init__(self, body=b"", **headers):
        super().__init__(body)
        self.headers = {k.replace("_", "-"): v for k, v in headers.items()}
        self.taken = 0

    def read(self, n=-1):
        b = super().read(n)
        self.taken += len(b)
        return b


@pytest.fixture
def web(monkeypatch):
    """web({address: body, Reply, code or (code, new address)}) -> list of addresses asked for."""
    asked = []

    def setup(pages):
        def fake(url):
            asked.append(url)
            p = pages.get(url, 404)
            code, where = p if isinstance(p, tuple) else (p, None)
            if isinstance(code, int):
                h = Message()
                if where:
                    h["Location"] = where
                raise urllib.error.HTTPError(url, code, "x", h, io.BytesIO(b""))
            if isinstance(p, Exception):
                raise p
            return p if isinstance(p, Reply) else Reply(p if isinstance(p, bytes) else p.encode() if isinstance(p, str) else json.dumps(p).encode())
        monkeypatch.setattr(ds, "_open", fake)
        return asked
    return setup


@pytest.mark.parametrize("url", [
    "http://storage.stapply.ai/jobs/v1/manifest.json", "https://evil.com/jobs/v1/manifest.json", "https://storage.stapply.ai.evil.com/jobs/v1/x",
    "https://evil-storage.stapply.ai/jobs/v1/x", "https://storage.stapply.ai/other/x", "https://storage.stapply.ai/jobs/v10/x",
    "https://storage.stapply.ai/jobs/v1/../../x", "https://storage.stapply.ai/jobs/v1/%2e%2e/x", "https://storage.stapply.ai/jobs/v1//x",
    "https://storage.stapply.ai:8443/jobs/v1/x", "https://storage.stapply.ai:bad/jobs/v1/x", "https://me:pw@storage.stapply.ai/jobs/v1/x",
    "https://storage.stapply.ai@evil.com/jobs/v1/x", "https://evil.com\\@storage.stapply.ai/jobs/v1/x", "https://storage.stapply.ai/jobs/v1/x?u=1",
    "https://storage.stapply.ai/jobs/v1/x#y", "file:///etc/passwd", "ftp://storage.stapply.ai/jobs/v1/x", "https://storage.stapply.ai/jobs/v1/a b",
    f"{RAW}/lever_companies.json", "", None, 5, {}])
def test_refused_addresses(url):
    with pytest.raises(ds.DatasetError):
        ds.check_url(url, "stapply")


def test_allowed_addresses():
    for src, (url, _) in ds.SOURCES.items():
        assert ds.check_url(url, src) == url
    assert ds.check_url(f"{S}/apple/jobs.csv", "stapply") and ds.check_url(f"{RAW}/lever_companies.json", "aggregator")
    for bad in ("https://raw.githubusercontent.com/other/repo/main/data/x.json", "https://api.github.com/user",
                f"https://raw.githubusercontent.com/{ds.REPO}-evil/main/data/x"):
        with pytest.raises(ds.DatasetError):
            ds.check_url(bad, "aggregator")


def test_redirects_are_checked_every_time(web):
    asked = web({f"{S}/a": (302, "/jobs/v1/b"), f"{S}/b": (301, "https://evil.com/x"), f"{S}/loop": (302, f"{S}/loop"),
                 f"{S}/down": (302, "http://storage.stapply.ai/jobs/v1/b"), f"{S}/ok": (307, f"{S}/c"), f"{S}/c": b"hi"})
    for start in ("a", "down"):
        with pytest.raises(ds.DatasetError, match="refused"):
            ds.open_url(f"{S}/{start}", "stapply")
    with pytest.raises(ds.DatasetError, match="too many"):
        ds.open_url(f"{S}/loop", "stapply")
    assert ds.open_url(f"{S}/ok", "stapply").read() == b"hi"
    assert all(u.startswith(S) for u in asked)


def test_urllib_does_not_follow_redirects_itself():
    assert ds._NoRedirect().redirect_request(None, None, 302, "x", {}, "https://evil.com") is None


@pytest.mark.parametrize("page", [404, 429, 500, OSError("x"), TimeoutError("timed out"), b"<html>", b"\xff\xfe", pytest.param(b"[" * 200000, id="deep"), [], {}, 7.5,
                                  {"by_ats": {}}, Reply(b"{}", Content_Encoding="gzip")])
def test_a_failed_index_is_an_error(page, web, capsys):
    web({ds.SOURCES["stapply"][0]: page})
    assert ds.main(["--source", "stapply"]) == 1
    got = capsys.readouterr()
    assert got.out == "" and got.err.startswith("ERROR")


def test_size_cap_counts_real_bytes(web, monkeypatch):
    monkeypatch.setattr(ds, "MAX_BYTES", 1000)
    big = Reply(b" " * 5000, Content_Length="10")  # the stated size is a lie
    web({ds.SOURCES["stapply"][0]: big})
    with pytest.raises(ds.DatasetError, match="limit"):
        ds.load("stapply")
    assert big.taken == 1001
    exact = Reply(b"x" * 1000)
    assert len(b"".join(ds.chunks(exact))) == 1000


def test_slow_download_is_stopped(monkeypatch):
    t = iter([0, 1, 500])
    monkeypatch.setattr(ds.time, "monotonic", lambda: next(t))
    monkeypatch.setattr(ds, "MAX_BYTES", 200000)
    with pytest.raises(ds.DatasetError, match="slow"):
        b"".join(ds.chunks(Reply(b"x" * 150000)))


def test_stapply_reads_only_what_the_limit_needs(web):
    body = Reply((HEAD + "".join(ROW.format(i, i) for i in range(20000))).encode())
    asked = web({ds.SOURCES["stapply"][0]: MANIFEST, f"{S}/apple/jobs.csv": body})
    rows, notes = ds.load("stapply", limit=2)
    assert rows[0] == {"company": "Apple", "title": "IT Intern, Summer", "location": "Dayton", "url": "https://a.com/0",
                       "posted_date": "2026-12-20", "work_mode": "remote", "ats": "apple", "req_id": "R0"}
    assert len(rows) == 2 and notes == [] and len(asked) == 2 and body.taken <= 65536


def test_cut_off_csv_drops_the_half_row(monkeypatch):
    full = (HEAD + ROW.format(1, 1) + ROW.format(2, 2)).encode()
    assert len(ds.csv_jobs(io.BytesIO(full), 9)) == 2
    assert len(ds.csv_jobs(io.BytesIO(full.rstrip(b"\n")), 9)) == 2  # no newline at the end is fine
    monkeypatch.setattr(ds, "MAX_BYTES", len(full) - 5)
    monkeypatch.setattr(ds, "chunks", lambda r, cut=None: iter([full[:-5]]) if cut.append(True) is None else None)
    assert [r["url"] for r in ds.csv_jobs(None, 9)] == ["https://a.com/1"]


def test_bad_file_is_noted_and_the_next_one_read(web):
    m = {"by_ats": {"a": {"csv": "https://evil.com/x.csv"}, "b": {"parquet": f"{S}/b/jobs.parquet"}, "c": {"csv": f"{S}/c.csv"},
                    "d": {"csv": f"{S}/d.csv"}}}
    asked = web({ds.SOURCES["stapply"][0]: m, f"{S}/c.csv": "<html>", f"{S}/d.csv": HEAD + ROW.format(1, 1)})
    rows, notes = ds.load("stapply")
    assert len(rows) == 1 and len(notes) == 3 and "refused" in notes[0] and "Parquet" in notes[1]
    assert not [u for u in asked if "evil" in u or "parquet" in u]
    with pytest.raises(ds.DatasetError, match="Parquet"):  # nothing else to read: say why
        ds.load("stapply", ats="b")


def test_file_count_is_limited(web):
    web({ds.SOURCES["stapply"][0]: {"by_ats": {f"x{i}": {"csv": f"{S}/{i}.csv"} for i in range(50)}}} | {f"{S}/{i}.csv": HEAD for i in range(50)})
    rows, notes = ds.load("stapply")
    assert rows == [] and len(notes) == 1 and "--ats" in notes[0]


def test_aggregator_lists_boards(web, capsys):
    asked = web({ds.SOURCES["aggregator"][0]: LISTING, f"{RAW}/lever_companies.json": ["10up-2", "a\u202e\x1b[2Jb", None, {"slug": "c"}]})
    assert ds.main(["--source", "aggregator", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [{"ats": "lever", "board": b} for b in ("10up-2", "a [2Jb", "c")]
    assert len(asked) == 2  # lookup tables are never downloaded


def test_dry_run_downloads_no_data_file(web, capsys):
    asked = web({ds.SOURCES["stapply"][0]: MANIFEST})
    assert ds.main(["--source", "stapply", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert len(asked) == 1 and "apple | csv | 2 jobs" in out and "meta" in out


def test_input_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ds, "_open", lambda url: pytest.fail("went online"))
    job = {"company": "A\u200bcme", "title": "<b>IT</b>\n- fake line\x1b[31m", "url": "https://a.com/1", "posted_at": "soon", "ats_type": "lever"}
    f = tmp_path / "x.json"

    def run(data, *more):
        f.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return ds.main(["--input-file", str(f), *more]), capsys.readouterr()
    code, got = run([job, {"title": "no link"}, {"title": "x", "url": "javascript:1"}, 5])
    lines = got.out.splitlines()
    assert code == 0 and lines[0] == "- Acme | IT - fake line [31m | no date |  | https://a.com/1"
    assert run({"jobs": [job] * 5}, "--limit", "2")[1].out.count("\n") == 2
    assert run([job], "--ats", "greenhouse")[0] == 1
    assert run([])[0] == 0 and run({"jobs": []})[1].out == "No records.\n"
    assert run(MANIFEST)[0] == 0 and run(LISTING)[0] == 0
    for bad in ("{", '"x"', {"a": 1}, [{}], [None]):
        assert run(bad)[0] == 1, bad
    monkeypatch.setattr(ds, "MAX_BYTES", 50)
    assert run([job] * 9)[0] == 1
    assert ds.main(["--input-file", str(tmp_path / "none.json")]) == 1
    assert ds.main(["--input-file", r"\\server\share\x.json"]) == 1
    assert ds.main(["--input-file", str(tmp_path)]) == 1


def test_input_csv(tmp_path, capsys):
    f = tmp_path / "x.csv"
    f.write_bytes(b"\xef\xbb\xbf" + (HEAD + ROW.format(1, 1)).encode())
    assert ds.main(["--input-file", str(f)]) == 0 and "IT Intern, Summer" in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], ["--source", "other"], ["--source", "stapply", "--limit", "0"], ["--source", "stapply", "--limit", "99999"],
                                  ["--source", "stapply", "--input-file", "x"]])
def test_bad_arguments(args):
    with pytest.raises(SystemExit):
        ds.main(args)


# ---------- --filter ----------
FHEAD = "company,title,location,url,posted_at,is_remote,ats_type,description\n"
GOOD_TEXT = "Watch Splunk alerts and manage Okta accounts."


def frow(n, company="Acme", title="SOC Analyst", location="Remote", posted="2026-12-20", remote="True", text=GOOD_TEXT):
    return f'{company},"{title}","{location}",https://jobs.example.com/{n},{posted},{remote},bamboohr,"{text}"\n'


def noise(count):
    return "".join(frow(f"n{i}", f"Shop {i}", "Pastry Chef", text="Bake bread.") for i in range(count))


@pytest.fixture
def mine(tmp_path, monkeypatch):
    """A made-up user in a temp folder: nothing here can read or change the real data/."""
    import rejects
    import tracker
    d = tmp_path / "data"
    d.mkdir()
    (d / "profile.json").write_text(json.dumps({"target_roles": ["SOC Analyst Intern"], "target_jobs": ["SOC Analyst"]}), encoding="utf-8")
    (d / "master_resume.md").write_text("# SKILLS\nSplunk, Okta, Wireshark\n", encoding="utf-8")
    monkeypatch.setattr(ds, "DATA", d)
    monkeypatch.setattr(tracker, "FILE", d / "tracker.csv")
    monkeypatch.setattr(tracker, "DB", d / "tracker.db")
    monkeypatch.setattr(rejects, "FILE", d / "scout_rejects.json")
    monkeypatch.setattr(rejects, "BANNED", d / "banned_sites.json")
    monkeypatch.setenv("JARVIS_TODAY", "2026-12-22")
    return d


@pytest.fixture
def run(mine, tmp_path, capsys):
    """run(csv rows or JSON value, *options) -> (exit code, hits, stderr), through the real command line."""
    def go(data, *more):
        f = tmp_path / ("in.csv" if isinstance(data, str) else "in.json")
        f.write_text(FHEAD + data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        code = ds.main(["--input-file", str(f), "--filter", "--json", *more])
        got = capsys.readouterr()
        return code, [json.loads(ln) for ln in got.out.splitlines()], got.err
    return go


@pytest.mark.parametrize("bad", [
    pytest.param({"posted": "2026-11-20"}, id="stale"),
    pytest.param({"posted": ""}, id="no-date"),
    pytest.param({"location": "Denver, CO", "remote": "False"}, id="far-away"),
    pytest.param({"location": "Remote, Germany"}, id="abroad"),
    pytest.param({"title": "Pastry Chef", "text": "Bake bread."}, id="other-field"),
    pytest.param({"title": "Senior SOC Analyst"}, id="senior"),
    pytest.param({"text": GOOD_TEXT + " Requires 5+ years of experience."}, id="dealbreaker"),
    pytest.param({"text": GOOD_TEXT + " Requires 2+ years of experience."}, id="over-level")])
def test_filter_drops_what_does_not_fit(bad, run):
    code, hits, _ = run(frow(1, "Bad Co", **bad) + frow(2))
    assert code == 0 and [h["company"] for h in hits] == ["Acme"]


def test_filter_keeps_local_and_summer_intern_jobs(run):
    _, hits, _ = run(frow(1, "A", location="Dayton, OH", remote="False")
                     + frow(2, "B", "Security Intern, Summer 2027", "Denver, CO", remote="False"))
    assert [h["company"] for h in hits] == ["A", "B"]


def test_filter_hit_is_a_candidate_with_no_verified_page(run):
    _, [hit], _ = run(frow(1))
    gate = hit.pop("gate")
    assert gate.startswith(("PASS", "WARN"))
    assert hit == {"company": "Acme", "role": "SOC Analyst", "source": "stapply", "url": "https://jobs.example.com/1", "employer_url": "",
                   "posted_date": "2026-12-20", "location": "Remote", "work_mode": "remote"}


def test_filter_drops_tracked_jobs(mine, run):
    import tracker
    row = {c: "" for c in tracker.COLS} | {"id": "x", "company": "Acme", "role": "SOC Analyst", "status": "applied"}
    tracker.save([row])
    before = tracker.DB.read_bytes()
    _, hits, _ = run(frow(1) + frow(2, "Beta"))
    assert [h["company"] for h in hits] == ["Beta"]
    assert tracker.DB.read_bytes() == before


def test_filter_reads_an_unmigrated_csv_tracker_without_migrating_it(mine, run):
    import csv
    import tracker
    with tracker.FILE.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, tracker.COLS, restval="")
        w.writeheader()
        w.writerow({"id": "x", "company": "Acme", "role": "SOC Analyst", "status": "applied"})
    assert run(frow(1))[1] == []
    assert not tracker.DB.exists()


def test_filter_saves_nothing(mine, run):
    before = {p.name: p.read_bytes() for p in mine.iterdir()}
    run(frow(1) + frow(2, "Bad Co", text=GOOD_TEXT + " Requires 5+ years of experience."))
    assert {p.name: p.read_bytes() for p in mine.iterdir()} == before


def test_filter_stops_cleanly_when_the_tracker_was_hand_edited(mine, run):
    import tracker
    tracker.save([])
    tracker.FILE.write_text("changed", encoding="utf-8")
    code, hits, err = run(frow(1))
    assert code == 1 and hits == [] and err.startswith("ERROR") and "import-csv" in err


def test_filter_without_a_profile_says_what_to_run(mine, run):
    (mine / "profile.json").unlink()
    code, _, err = run(frow(1))
    assert code == 1 and "jarvis onboard" in err


def test_filter_lists_a_repeated_job_once(run):
    _, hits, _ = run(frow(1, location="Denver, CO", remote="False") + frow(2) + frow(3, "ACME", "soc analyst"))
    assert [h["url"] for h in hits] == ["https://jobs.example.com/2"]  # the far-away copy does not hide the remote one
    _, hits, err = run(frow(1) + frow(2, "Acme Inc"))  # same employer, spelled differently
    assert len(hits) == 1 and "1 tracked or repeated" in err


def test_days_zero_leaves_age_to_the_tracker_gate(run):
    old, ancient = frow(1, posted="2026-11-20"), frow(2, "Beta", posted="2026-01-01")
    assert run(old + ancient)[1] == []
    assert [h["company"] for h in run(old + ancient, "--days", "0")[1]] == ["Acme"]


def test_filter_streams_past_unrelated_rows_and_stops_at_the_limit(mine, web, capsys):
    body = Reply((FHEAD + noise(300) + "".join(frow(i, f"Co {i}") for i in range(5)) + noise(20000)).encode())
    web({ds.SOURCES["stapply"][0]: {"by_ats": {"bamboohr": {"csv": f"{S}/b.csv"}}}, f"{S}/b.csv": body})
    assert ds.main(["--source", "stapply", "--filter", "--json", "--limit", "3"]) == 0
    hits = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()]
    assert [h["company"] for h in hits] == ["Co 0", "Co 1", "Co 2"] and body.taken <= 65536


def test_filter_keeps_hits_when_the_download_breaks_off(mine, web, capsys):
    class Broken(Reply):
        def read(self, n=-1):
            b = super().read(n)
            if not b:
                raise OSError("gone")
            return b
    web({ds.SOURCES["stapply"][0]: {"by_ats": {"bamboohr": {"csv": f"{S}/b.csv"}}}, f"{S}/b.csv": Broken((FHEAD + frow(1) + noise(3)).encode())})
    assert ds.main(["--source", "stapply", "--filter", "--json"]) == 0
    got = capsys.readouterr()
    assert json.loads(got.out)["company"] == "Acme" and "broke off" in got.err


def test_filter_fails_when_no_file_could_be_read(mine, web, capsys):
    web({ds.SOURCES["stapply"][0]: {"by_ats": {"bamboohr": {"csv": f"{S}/b.csv"}}}})
    assert ds.main(["--source", "stapply", "--filter"]) == 1
    assert "HTTP 404" in capsys.readouterr().err


def test_max_mb_bounds_what_is_read(mine, web, capsys):
    def go(mb):
        body = Reply((FHEAD + noise(20000) + frow(1)).encode())  # the match is after the first MB
        web({ds.SOURCES["stapply"][0]: {"by_ats": {"bamboohr": {"csv": f"{S}/b.csv"}}}, f"{S}/b.csv": body})
        assert ds.main(["--source", "stapply", "--filter", "--json", "--max-mb", mb]) == 0
        return capsys.readouterr(), body.taken
    got, taken = go("1")
    assert got.out == "" and "--max-mb" in got.err and taken == 1024 * 1024 + 1
    got, taken = go("5")
    assert json.loads(got.out)["company"] == "Acme" and "--max-mb" not in got.err


def test_one_huge_description_does_not_end_the_scan(run):
    import csv
    before = csv.field_size_limit()
    _, hits, err = run(frow(1, "Long Co", "Pastry Chef", text="x" * 200000) + frow(2) + noise(3), "--limit", "1")
    assert [h["company"] for h in hits] == ["Acme"] and "NOTE" not in err
    assert csv.field_size_limit() == before  # the limit is shared by every script in the process


def test_filter_json_file(run):
    row = {"company": "Acme", "title": "Systems Associate", "url": "https://jobs.example.com/1", "posted_at": "2026-12-20", "is_remote": True}
    text = "<p>Splunk, Okta and Wireshark</p>"  # the title alone does not match: the text must be read
    assert run([row])[1] == []
    assert len(run([row | {"description": text}])[1]) == len(run({"jobs": [row | {"body": text}]})[1]) == 1
    for not_jobs in (["10up", "acme"], LISTING, MANIFEST):
        code, hits, err = run(not_jobs)
        assert code == 1 and hits == [] and "not jobs" in err


def test_filter_text_output_and_summary(mine, tmp_path, capsys):
    f = tmp_path / "x.csv"
    f.write_text(FHEAD + frow(1) + noise(2), encoding="utf-8")
    assert ds.main(["--input-file", str(f), "--filter"]) == 0
    got = capsys.readouterr()
    assert got.out == "- Acme | SOC Analyst | 2026-12-20 | Remote | FIND IT | https://jobs.example.com/1\n"
    assert "3 jobs read" in got.err and "1 match" in got.err


@pytest.fixture
def live(monkeypatch):
    import liveness
    asked = []

    def setup(answers):
        def check(url):
            asked.append(url)
            a = answers[url.rsplit("/", 1)[1]]
            if isinstance(a, Exception):
                raise a
            return a, "test"
        monkeypatch.setattr(liveness, "check", check)
        monkeypatch.setattr(liveness, "GAP", 0)
        return asked
    return setup


def test_check_live_drops_only_closed(run, live):
    asked = live({"1": "open", "2": "closed", "3": "unknown", "4": AttributeError("odd answer")})
    _, hits, err = run("".join(frow(i, f"Co {i}") for i in range(1, 5)) + noise(3), "--check-live")
    assert [(h["company"], h["live"]) for h in hits] == [("Co 1", "open"), ("Co 3", "unknown"), ("Co 4", "unknown")]
    assert all(h["employer_url"] == "" for h in hits) and "1 closed" in err
    assert len(asked) == 4  # matches only, never the unrelated rows


def test_check_live_never_sends_a_link_curl_would_expand(run, live):
    asked = live({})
    _, [hit], _ = run(frow("[1-9999]"), "--check-live")
    assert hit["live"] == "unknown" and asked == []


def test_no_live_check_unless_asked(run, live):
    asked = live({})
    _, [hit], _ = run(frow(1))
    assert asked == [] and "live" not in hit


@pytest.mark.parametrize("args, why", [
    (["--source", "aggregator", "--filter"], "board names, not jobs"),
    (["--source", "stapply", "--filter", "--max-mb", "0"], "1 to 50"), (["--source", "stapply", "--filter", "--max-mb", "51"], "1 to 50"),
    (["--source", "stapply", "--filter", "--days", "-1"], "--days"), (["--source", "stapply", "--filter", "--dry-run"], "--dry-run"),
    (["--source", "stapply", "--check-live"], "--filter"), (["--source", "stapply", "--days", "3"], "--filter")])
def test_bad_filter_arguments(args, why, monkeypatch, capsys):
    monkeypatch.setattr(ds, "_open", lambda url: pytest.fail("went online"))
    with pytest.raises(SystemExit):
        ds.main(args)
    assert why in capsys.readouterr().err.splitlines()[-1]


def test_screen_can_leave_the_reject_list_alone(mine):
    import jobspy_scout as js
    import rejects
    c = {"company": "Bad Co", "role": "SOC Analyst", "url": "https://jobs.example.com/1", "_text": "Requires 5+ years of experience."}
    assert len(js.screen([c], known=[], save=False)[2]) == 1 and not rejects.FILE.exists()
    assert len(js.screen([c], known=[])[2]) == 1 and rejects.FILE.exists()


def test_nothing_runs_it_by_itself():
    for f in (ROOT / "scripts").glob("*.py"):
        if f.name != "ats_dataset.py":
            assert not re.search(r"import ats_dataset|ats_dataset\.py", f.read_text(encoding="utf-8")), f.name
