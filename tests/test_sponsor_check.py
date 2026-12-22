"""sponsor_check: offline H-1B lookup in the user's own CSV. No real data/.
Run: python jarvis_cli.py test tests/test_sponsor_check.py
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import sponsor_check as sp  # noqa: E402

ROWS = "Employer Name,City,Filings\nACME ROBOTICS INC.,Dayton,12\nAcme Robotics LLC,Austin,3\nGlobex Corporation,Reno,5\nAmazon.com Services LLC,Seattle,900\n"


@pytest.fixture(autouse=True)
def table(tmp_path, monkeypatch):
    p = tmp_path / "h1b.csv"
    p.write_text(ROWS, encoding="utf-8")
    monkeypatch.setattr(sp, "CSV", p)
    monkeypatch.setattr(sp, "fuzz", None)
    return p


def run(capsys, *argv):
    code = sp.main(list(argv))
    return code, capsys.readouterr()


def as_json(capsys, *argv):
    code, got = run(capsys, *argv, "--json")
    return code, json.loads(got.out)


def test_missing_file_is_not_an_error(table, capsys):
    table.unlink()
    code, got = run(capsys, "Acme")
    assert code == 0 and "not configured" in got.out
    code, res = as_json(capsys, "Acme", "--csv", str(table))
    assert code == 0 and res["status"] == "not configured" and res["matches"] == []


def test_exact_match_ignores_case_and_endings(capsys):
    code, res = as_json(capsys, "Acme Robotics")
    assert (code, res["status"], res["total"]) == (0, "exact", 2)
    assert res["matches"][0]["row"] == {"Employer Name": "ACME ROBOTICS INC.", "City": "Dayton", "Filings": "12"}
    _, got = run(capsys, "acme robotics, inc")
    assert "EXACT" in got.out and "Filings: 12" in got.out and "do not prove" in got.out and "fuzzy" not in got.out.lower()


@pytest.mark.parametrize("query,employer", [("Acme Robotic", "ACME ROBOTICS INC."), ("Robotics Acme", "ACME ROBOTICS INC."),
                                            ("Amazon", "Amazon.com Services LLC")])
def test_fuzzy_is_labelled(capsys, query, employer):
    _, res = as_json(capsys, query)
    assert res["status"] == "fuzzy" and res["matches"][0]["employer"] == employer
    assert res["matches"][0]["match"] == "fuzzy" and 0 < res["matches"][0]["score"] <= 100
    _, got = run(capsys, query)
    assert "FUZZY" in got.out and "[fuzzy " in got.out and "do not prove" in got.out


def test_rapidfuzz_is_used_when_installed(capsys, monkeypatch):
    monkeypatch.setattr(sp, "fuzz", SimpleNamespace(token_sort_ratio=lambda a, b: 91.4 if b == "globex" else 0.0))
    _, res = as_json(capsys, "Something")
    assert [(m["employer"], m["score"]) for m in res["matches"]] == [("Globex Corporation", 91)]


def test_no_match(capsys):
    code, res = as_json(capsys, "Umbrella")
    assert (code, res["status"], res["matches"]) == (0, "none", [])
    assert "No match" in run(capsys, "Umbrella")[1].out


@pytest.mark.parametrize("header", ["employer_name", "EMPLOYER", "Company Name", "company", "Sponsor", "Employer (Petitioner) Name", "name"])
@pytest.mark.parametrize("sep", [",", ";", "\t"])
def test_headers_bom_and_separators(table, capsys, header, sep):
    table.write_text(f"{header}{sep}year\nGlobex{sep}2025\n", encoding="utf-8-sig")
    _, res = as_json(capsys, "Globex Corp")
    assert res["status"] == "exact" and res["matches"][0]["row"]["year"] == "2025"


@pytest.mark.parametrize("raw,word", [(b"", "empty"), (b"\n", "blank"), (b"city,year\nReno,2025\n", "no employer column"),
                                      (b"employer\n" + b"x" * 200_000 + b"\n", "readable CSV")],
                         ids=["empty", "blank", "no_column", "huge_cell"])
def test_bad_csv_gives_a_reason(table, capsys, raw, word):
    table.write_bytes(raw)
    code, got = run(capsys, "Acme")
    assert code == 1 and word in got.err and "Traceback" not in got.err
    code, res = as_json(capsys, "Acme")
    assert code == 1 and res["status"] == "error" and word in res["note"]


def test_folder_instead_of_file(tmp_path, capsys):
    assert run(capsys, "Acme", "--csv", str(tmp_path))[0] == 1


def test_odd_rows_and_terminal_codes(table, capsys):
    table.write_bytes(b"employer,city\nGlobex,\x1b[31mReno\xff,extra,cells\nGlobex\n,\n\nGlobex Inc,\xc2\x9b2J\n")
    code, got = run(capsys, "Globex")
    assert code == 0 and "3 row(s)" in got.out and "\x1b" not in got.out and "\x9b" not in got.out


def test_long_lists_are_cut(table, capsys):
    table.write_text("employer\n" + "Globex\n" * 25, encoding="utf-8")
    _, got = run(capsys, "Globex")
    assert "25 row(s)" in got.out and "(15 more not shown)" in got.out


def test_usage_errors(capsys):
    assert run(capsys, "  ")[0] == 2
    with pytest.raises(SystemExit) as e:
        sp.main([])
    assert e.value.code == 2
