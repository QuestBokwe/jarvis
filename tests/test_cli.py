"""The `jarvis` command: every command is listed in help, and the simple ones work without Claude."""
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import jarvis_cli as cli  # noqa: E402


def listed():
    return {sig.split()[0] for _, rows in cli.GROUPS for sig, _, _ in rows}


def test_help_and_commands_match():
    assert listed() | {"help"} == set(cli.COMMANDS), "every command needs a help line, and every help line a command"


def test_help_runs(capsys):
    assert cli.main([]) == 0
    text = capsys.readouterr().out
    assert "setup [resume file]" in text and "jarvis onboard" in text and "my-resume" in text
    assert cli.main(["help", "applied"]) == 0 and "--earlier" in capsys.readouterr().out


def test_unknown_command(capsys):
    assert cli.main(["bogus"]) == 2 and "jarvis help" in capsys.readouterr().out


def test_needs_setup_first(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    for cmd in ("today", "find", "ready", "jobs", "due", "onboard"):
        assert cli.main([cmd]) == 1, cmd
    assert "jarvis setup" in capsys.readouterr().out


def test_usage_errors(capsys):
    for cmd in (["applied"], ["skip"], ["outcome", "x"], ["undo"], ["job"], ["add-board"], ["remind", "soon"]):
        assert cli.main(cmd) == 2, cmd
    capsys.readouterr()


def test_add_board_refuses_unreadable_links(capsys):
    assert cli.main(["add-board", "https://www.example.com/careers"]) == 1
    assert "Apply" in capsys.readouterr().out


def test_schedule_prints_runnable_commands(capsys):
    assert cli.main(["schedule"]) == 0
    text = capsys.readouterr().out
    assert "jarvis_cli.py" in text and "run-due" in text and "find" in text


def test_claude_missing(monkeypatch, capsys):
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    assert cli.main(["chat"]) == 1 and "code.claude.com" in capsys.readouterr().out


def test_practice_stats_shows_stats_not_a_question(monkeypatch, capsys):
    drill = cli.lib("drill")
    monkeypatch.setattr(drill, "stats", lambda: "3/30 questions seen")
    monkeypatch.setattr(drill, "next_question", lambda: "a new question")
    assert cli.main(["practice", "stats"]) == 0
    assert capsys.readouterr().out == "3/30 questions seen\n"
    assert cli.main(["help", "practice"]) == 0 and "stats" in capsys.readouterr().out


def test_backup_leaves_the_cleanup_to_the_weekly_backup(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "script", lambda name, *a: calls.append((name, a)) or 0)
    assert cli.main(["backup"]) == 0
    assert calls == [("backup", ("weekly",))]  # backup.py weekly runs tidy itself


def test_license_uses_the_current_format():
    conf = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert conf["project"]["license"] == "MIT" and conf["build-system"]["requires"] == ["setuptools>=77"]
    assert conf["project"]["license-files"] == ["LICENSE"] and (ROOT / "LICENSE").is_file()


def test_find_free_runs_only_the_board_scan(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    calls = []
    monkeypatch.setattr(cli, "script", lambda name, *a: calls.append((name, a)) or 0)
    cli.main(["find", "--free", "--workday"])
    cli.main(["find"])
    assert calls == [("deep_scan", ("--workday",)), ("run_task", ("scout",))]


def test_no_crash_before_setup_or_on_a_bad_number(tmp_path, monkeypatch, capsys):
    """2026-12-22: `practice` before setup and `due abc` ended in a traceback, and `run-due` filed "drill failed"."""
    assert cli.main(["due", "abc"]) == 2 and "jarvis due 14" in capsys.readouterr().out
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "script", lambda *a: (_ for _ in ()).throw(AssertionError("must not run")))
    monkeypatch.setattr(cli.lib("drill"), "BANK", tmp_path / "none.json")
    for cmd in ("practice", "run-due"):
        assert cli.main([cmd]) == 1 and "jarvis setup" in capsys.readouterr().out, cmd
