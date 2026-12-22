"""preflight --snapshot writes fixed words and yes/no only: never a path, a name, an address or a key."""
import json

import preflight

LEAKY = [("PASS", "claude CLI", "2.1"), ("PASS", "safety hook", "4/4"), ("PASS", "safety hook command", "ok"),
         ("PASS", "settings.json", "valid"), ("PASS", "data folder", "writable"),
         ("WARN", "profile.json", r"C:\Users\jane\data jane@example.com https://x.example sk-ant-123 Jane Doe")]


def test_snapshot_holds_no_details(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(preflight, "run_checks", lambda: LEAKY)
    f = tmp_path / "new" / "readiness.json"
    assert preflight.main(["--snapshot", str(f)]) == 0
    text = f.read_text(encoding="utf-8")
    for leak in ("jane", "Jane", "@", "\\", "/", "http", "sk-", str(tmp_path)):
        assert leak not in text, leak
    snap = json.loads(text)
    assert snap.pop("status") == "needs_attention"
    assert snap and all(isinstance(v, bool) for v in snap.values())
    assert snap["hook_ok"] and snap["python_ok"]
    assert capsys.readouterr().out.strip() == preflight.format_report(LEAKY)


def test_default_place_and_failed_checks(tmp_path, monkeypatch):
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    monkeypatch.setattr(preflight, "run_checks", lambda: [*LEAKY, ("FAIL", "safety hook command", "x")])
    assert preflight.main(["--snapshot"]) == 1
    snap = json.loads((tmp_path / "logs" / "readiness.json").read_text(encoding="utf-8"))
    assert snap["status"] == "not_ready" and not snap["hook_ok"] and not snap["data_dir_present"]


def test_without_the_flag_nothing_is_written(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(preflight, "ROOT", tmp_path)
    monkeypatch.setattr(preflight, "run_checks", lambda: LEAKY)
    assert preflight.main([]) == 0 and not list(tmp_path.iterdir())
    assert capsys.readouterr().out == preflight.format_report(LEAKY) + "\n"
    assert preflight.main(["--snapshto"]) == 2
