"""setup --force with someone else's resume must not keep the old name on new packets (2026-12-22)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import resume_intake as ri  # noqa: E402

BODY = "\n\n## EXPERIENCE\nStaff Accountant, Example Co, 2022 to now. " + "Reconciled accounts and prepared journal entries. " * 6
ANA = "# Ana Sample\nAustin, TX | ana@example.com | 512-555-0100" + BODY
BEN = "# Ben Example\nTulsa, OK | ben@example.com | 918-555-0100" + BODY


def intake(tmp_path, text, force=False):
    src = tmp_path / "r.md"
    src.write_text(text, encoding="utf-8")
    return ri.intake(src, force=force, data=tmp_path / "data")


def profile(tmp_path, name="profile.json"):
    return json.loads((tmp_path / "data" / name).read_text(encoding="utf-8"))


def onboarded(tmp_path):
    """Ana after onboarding: her own titles, field settings and a confirmed answer."""
    intake(tmp_path, ANA)
    data = tmp_path / "data"
    p = profile(tmp_path)
    p["target_jobs"], p["work_authorization"] = ["Staff Accountant"], "yes"
    (data / "profile.json").write_text(json.dumps(p), encoding="utf-8")
    (data / "field.json").write_text('{"level": "mid"}', encoding="utf-8")
    (data / "answers.json").write_text('{"sql": "Ana used SQL"}', encoding="utf-8")
    return data


def test_another_person_starts_a_new_profile_and_keeps_the_old_files(tmp_path):
    data = onboarded(tmp_path)
    res = intake(tmp_path, BEN, force=True)
    p = profile(tmp_path)
    assert (p["name"], p["contact"]["email"], p["contact"]["phone"]) == ("Ben Example", "ben@example.com", "918-555-0100")
    assert "Ana Sample" not in json.dumps(p) and "ana@" not in json.dumps(p) and p["work_authorization"] == ri.ASK
    assert not (data / "field.json").exists() and not (data / "answers.json").exists()
    assert profile(tmp_path, "profile.bak.json")["name"] == "Ana Sample"
    assert (data / "field.bak.json").exists() and (data / "answers.bak.json").exists()
    assert res["name"] == "Ben Example" and res["replaced"] == "Ana Sample"


def test_same_person_keeps_answers_and_gets_new_contact_details(tmp_path):
    data = onboarded(tmp_path)
    res = intake(tmp_path, ANA.replace("Ana Sample", "Ana B. Sample").replace("512-555-0100", "512-555-0199"), force=True)
    p = profile(tmp_path)
    assert p["contact"]["phone"] == "512-555-0199" and p["contact"]["email"] == "ana@example.com"
    assert p["target_jobs"] == ["Staff Accountant"] and p["work_authorization"] == "yes"
    assert (data / "field.json").exists() and (data / "answers.json").exists() and not res["replaced"]


def test_a_resume_without_a_name_keeps_the_profile(tmp_path):
    onboarded(tmp_path)
    res = intake(tmp_path, "CURRICULUM VITAE" + BODY, force=True)
    assert profile(tmp_path)["name"] == "Ana Sample" and not res["replaced"]


def test_without_force_nothing_changes(tmp_path):
    onboarded(tmp_path)
    before = profile(tmp_path)
    intake(tmp_path, BEN)
    assert profile(tmp_path) == before


def test_the_user_is_told(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ri, "DATA", tmp_path / "data")
    onboarded(tmp_path)
    (tmp_path / "r.md").write_text(BEN, encoding="utf-8")
    assert ri.main([str(tmp_path / "r.md"), "--force"]) == 0
    text = capsys.readouterr().out
    assert "Ben Example" in text and "Ana Sample" in text and ".bak.json" in text
