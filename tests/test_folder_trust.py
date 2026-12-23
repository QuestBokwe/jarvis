"""`jarvis check` says when Claude Code does not trust the folder yet (2026-12-22: it reported no problem, while Claude
ignored every Jarvis permission and refused its scripts)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import jarvis_cli as cli  # noqa: E402
import preflight  # noqa: E402


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))

    def write(projects):
        (tmp_path / ".claude.json").write_text(json.dumps({"projects": projects}), encoding="utf-8")
    return write


def test_trusted_folder_is_fine(config):
    here = preflight.ROOT.as_posix()
    config({here: {"hasTrustDialogAccepted": True}})
    assert preflight.trust_problem() == ""
    config({here[0].lower() + here[1:]: {"hasTrustDialogAccepted": True}} if sys.platform == "win32" else {here: {"hasTrustDialogAccepted": True}})
    assert preflight.trust_problem() == ""  # Claude Code saves C: and c: both


def test_untrusted_or_never_opened_folder_says_what_to_do(config):
    for projects in ({preflight.ROOT.as_posix(): {"hasTrustDialogAccepted": False}}, {}, {preflight.ROOT.parent.as_posix(): {"hasTrustDialogAccepted": True}}):
        config(projects)
        assert "Yes, I trust this folder" in preflight.trust_problem()


@pytest.mark.parametrize("raw", [None, "{", "[]", '{"projects": []}', '{"projects": {"x": 3}}'])
def test_missing_or_odd_file_never_crashes(tmp_path, monkeypatch, raw):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    if raw is not None:
        (tmp_path / ".claude.json").write_text(raw, encoding="utf-8")
    assert preflight.trust_problem()


def test_check_lists_it_as_a_warning(config, monkeypatch):
    config({})
    assert [lv for lv, name, _ in preflight.run_checks() if name == "folder trust"] == ["WARN"]
    config({preflight.ROOT.as_posix(): {"hasTrustDialogAccepted": True}})
    assert [lv for lv, name, _ in preflight.run_checks() if name == "folder trust"] == ["PASS"]


def test_find_warns_before_the_long_scan(config, monkeypatch, capsys):
    config({})
    monkeypatch.setattr(cli, "need_data", lambda: True)
    monkeypatch.setattr(cli.lib("field"), "sample_left", lambda data=None: [])
    monkeypatch.setattr(cli, "ask_agents", lambda rt: 1)
    monkeypatch.setattr(cli, "script", lambda *a: 0)
    monkeypatch.setenv("JARVIS_AGENTS", "1")
    assert cli.main(["find"]) == 0
    assert "Yes, I trust this folder" in capsys.readouterr().out
