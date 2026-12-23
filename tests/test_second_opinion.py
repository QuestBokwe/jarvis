"""Every packet gets a review by a second agent, as the README says. 2026-12-22: a solo scan reviewed its own packets,
and in team mode nobody did it: the builders skip that step because they cannot start agents."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_task  # noqa: E402

SKILLS = ROOT / ".claude" / "skills"


def read(name):
    return (SKILLS / name).read_text(encoding="utf-8")


def test_solo_mode_still_starts_a_reviewer():
    words = run_task.team_words(1)
    assert "Solo mode" in words and "step 5b" in words and "fresh reviewer agent" in words


def test_the_packet_round_asks_for_the_review(monkeypatch):
    for n in (1, 3):
        prompts = []
        waiting = [["a-1", "b-2"], []]
        monkeypatch.setattr(run_task, "_unpacked", lambda: waiting.pop(0))
        monkeypatch.setattr(run_task, "team_now", lambda step, n=None, size=n: (size, ""))
        monkeypatch.setattr(run_task.jarvis_run, "run", lambda p, **k: prompts.append(p) or {"status": "ok", "duration_s": 5, "text": ""})
        run_task.finish_packets({"status": "ok", "duration_s": 5, "text": ""}, 9000, 100, "scout")
        assert "step 5b" in prompts[0] and "fresh reviewer agent" in prompts[0], n


def test_whoever_starts_builders_does_the_review():
    assert "the one who started you" in read("team-scan/packet-brief.md")
    assert "step 5b" in read("job-scout/SKILL.md")
    assert "never review your own packet" in read("tailor-application/SKILL.md").lower()
