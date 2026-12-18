"""jarvis find runs as a team (default 3 agents, 2026-12-15): team size, the reading split, the --agents option."""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import jarvis_cli as cli  # noqa: E402
import run_task  # noqa: E402
import team  # noqa: E402


def test_team_size(monkeypatch, tmp_path):
    monkeypatch.delenv("JARVIS_AGENTS", raising=False)
    monkeypatch.setattr(run_task, "ROOT", tmp_path)
    assert run_task.agents() == 3  # no profile: default
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.json").write_text(json.dumps({"agents": 4}), encoding="utf-8")
    assert run_task.agents() == 4
    for raw, want in (("1", 1), ("15", 15), ("50", 20), ("0", 1), ("lots", 3)):
        monkeypatch.setenv("JARVIS_AGENTS", raw)
        assert run_task.agents() == want, raw
    assert "Solo mode" in run_task.team_words(1) and "Team mode with 10 agents" in run_task.team_words(10, auto=False)
    assert "auto mode is off" in run_task.team_words(3, auto=False) and "team.py room" in run_task.team_words(3, auto=True)


def test_auto_mode_is_off_unless_turned_on(monkeypatch, tmp_path):
    monkeypatch.delenv("JARVIS_AUTO_AGENTS", raising=False)
    monkeypatch.setattr(run_task, "ROOT", tmp_path)
    assert run_task.auto_agents() is False
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.json").write_text(json.dumps({"auto_agents": True}), encoding="utf-8")
    assert run_task.auto_agents() is True
    monkeypatch.setenv("JARVIS_AUTO_AGENTS", "0")
    assert run_task.auto_agents() is False


def test_memory_advice_says_what_fits():
    assert run_task.capacity(free_gb=2.7) == 2 and run_task.capacity(free_gb=0.2) == 1 and run_task.capacity(free_gb=None) is None
    low = run_task.memory_advice(10, free_gb=2.7)
    assert "2.7 GB" in low and "about 2" in low and "Team set to 10" in low and "checks again" in low
    assert "up to 9" in run_task.memory_advice(3, free_gb=8)
    assert "can't be read" in run_task.memory_advice(3, free_gb=None)


def test_find_asks_how_many_agents(monkeypatch):
    monkeypatch.delenv("JARVIS_AGENTS", raising=False)
    monkeypatch.setattr(run_task, "agents", lambda: 3)
    monkeypatch.setattr(run_task, "memory_advice", lambda n: f"advice {n}")
    answers = iter(["abc", "7"])
    assert cli.ask_agents(run_task, ask=lambda _: next(answers), tty=True) == 7
    assert cli.ask_agents(run_task, ask=lambda _: "", tty=True) == 3          # Enter keeps the team
    assert cli.ask_agents(run_task, ask=lambda _: "q", tty=True) is None      # cancel
    assert cli.ask_agents(run_task, ask=lambda _: 1 / 0, tty=False) == 3      # scheduled run: no question


def test_team_shrinks_when_memory_is_low():
    assert run_task.fit_to_memory(10, free_gb=9) == (10, "")
    n, note = run_task.fit_to_memory(10, free_gb=2.7)
    assert n == 2 and "2.7 GB" in note and "instead of 10" in note
    assert run_task.fit_to_memory(10, free_gb=0.2)[0] == 1  # never zero
    assert run_task.fit_to_memory(10, free_gb=None) == (10, "")  # unknown: no limit
    assert run_task.fit_to_memory(1, free_gb=0.1) == (1, "")
    free = run_task.free_memory_gb()
    assert free is None or free > 0


def test_room_follows_free_memory():
    assert team.room(10, 0, free_gb=8)[0] == 10      # plenty: whole team
    assert team.room(10, 0, free_gb=1.6)[0] == 1     # tight: 1 starts, the rest wait
    assert team.room(10, 3, free_gb=0.3)[0] == 0     # memory dropped: none added, running ones finish
    assert team.room(10, 3, free_gb=6.0)[0] == 7     # memory freed: more join, never past the team
    assert team.room(10, 0, free_gb=0.1)[0] == 1     # nothing running: always one, so work goes on
    assert team.room(10, 10, free_gb=9)[0] == 0
    assert team.room(4, 1, free_gb=None)[0] == 3     # unknown memory: fill the team
    assert "free memory 1.6 GB" in team.room(10, 0, free_gb=1.6)[1]
    assert "team.py room" in run_task.team_words(10, auto=True)


def test_split_shares_jobs_without_duplicates(tmp_path):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    jobs = [{"company": f"Co{i}", "role": "Operations Coordinator", "url": f"https://x/{i}"} for i in range(7)]
    a.write_text("\n".join(json.dumps(j) for j in jobs) + "\nnot json\n", encoding="utf-8")
    dup = {"company": "Co1", "role": "Operations Coordinator", "url": "https://other/1"}  # same company + title
    b.write_text(json.dumps(jobs[0]) + "\n" + json.dumps(dup) + "\n" + json.dumps({"company": "", "role": "x"}), encoding="utf-8")
    out = team.split(3, [a, b, tmp_path / "missing.jsonl"], out_dir=tmp_path / "parts", today=date(2026, 12, 15))
    assert [n for _, n in out] == [3, 2, 2] and out[0][0].name == "2026-12-15-part-1.jsonl"
    seen = [json.loads(ln)["company"] for p, _ in out for ln in p.read_text(encoding="utf-8").splitlines()]
    assert sorted(seen) == sorted(f"Co{i}" for i in range(7))


def test_find_agents_option(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.delenv("JARVIS_AGENTS", raising=False)
    monkeypatch.delenv("JARVIS_AUTO_AGENTS", raising=False)
    calls = []
    monkeypatch.setattr(cli, "script", lambda name, *a: calls.append((name, a)) or 0)
    assert cli.main(["find", "--agents", "5"]) == 0 and calls == [("run_task", ("scout",))]
    import os
    assert os.environ["JARVIS_AGENTS"] == "5"
    for bad in (["find", "--agents"], ["find", "--agents", "0"], ["find", "--agents", "25"], ["find", "--agents", "x"]):
        assert cli.main(bad) == 2, bad
    monkeypatch.setenv("JARVIS_AUTO_AGENTS", "0")
    assert cli.main(["find", "--auto"]) == 0 and os.environ["JARVIS_AUTO_AGENTS"] == "1"
    os.environ.pop("JARVIS_AUTO_AGENTS", None)
    os.environ.pop("JARVIS_AGENTS", None)


def test_find_check_only_shows_memory(monkeypatch, tmp_path, capsys):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.delenv("JARVIS_AUTO_AGENTS", raising=False)
    monkeypatch.setattr(run_task, "memory_advice", lambda n: "MEMORY LINE")
    calls = []
    monkeypatch.setattr(cli, "script", lambda name, *a: calls.append(name) or 0)
    assert cli.main(["find", "--check"]) == 0 and calls == []  # nothing runs
    assert "MEMORY LINE" in capsys.readouterr().out
    skill = (ROOT / ".claude" / "skills" / "jarvis" / "SKILL.md").read_text(encoding="utf-8")
    assert "name: jarvis" in skill and "find --check" in skill
