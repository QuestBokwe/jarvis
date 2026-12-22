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


def test_nothing_runs_it_by_itself():
    for f in (ROOT / "scripts").glob("*.py"):
        if f.name != "ats_dataset.py":
            assert not re.search(r"import ats_dataset|ats_dataset\.py", f.read_text(encoding="utf-8")), f.name
