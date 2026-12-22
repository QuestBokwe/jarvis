"""Tests never write to the real source log, answer bank, backup status or run stage."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

_ROOT = Path(__file__).resolve().parent.parent


def _own_data():
    """True when data/ holds someone's real setup (onboarding writes field.json; the profile no longer matches the
    sample). The tests expect the sample setup, so they would fail on it, and some write files under data/."""
    prof, sample = _ROOT / "data" / "profile.json", _ROOT / "examples" / "data" / "profile.json"
    if (_ROOT / "data" / "field.json").exists():
        return True
    try:
        return prof.exists() and prof.read_text(encoding="utf-8") != sample.read_text(encoding="utf-8")
    except OSError:
        return False


def _seed():
    """A fresh clone has no data/ folder. Seed it from examples/data; existing files are never overwritten."""
    for src in (_ROOT / "examples" / "data").rglob("*"):
        dst = _ROOT / "data" / src.relative_to(_ROOT / "examples" / "data")
        if src.is_file() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())


def pytest_configure(config):
    # Runs before test files are imported (some read data/ at import), and before anything is written.
    if _own_data():
        pytest.exit("This folder has your own Jarvis setup in data/, and these tests expect the sample setup.\n"
                    "Run them with:  jarvis test   (it tests a clean copy of the code and never touches your data)",
                    returncode=4)
    _seed()
    # The shipped defaults have no area (only remote passes). The tests use a sample user near Dayton, Ohio,
    # set here before any test file imports field and builds its patterns.
    import field
    field.DEFAULT_LOCAL = r"dayton|columbus|\bohio\b|\boh\b"
    field.DEFAULT_HOME = r"\bohio\b|\bOH\b"
    field.DEFAULT_SEARCH = "Dayton, OH"


@pytest.fixture(autouse=True)
def _no_real_files(tmp_path_factory, monkeypatch):
    import answers
    import backup
    import run_task
    import source_health
    import taskq
    monkeypatch.setitem(sys.modules, "keyring", None)  # never the real password store, even where it is installed
    d = tmp_path_factory.mktemp("state")
    monkeypatch.setattr(source_health, "RUNS", d / "scout_runs")
    monkeypatch.setattr(answers, "FILE", d / "answers.json")
    monkeypatch.setattr(backup, "STATUS", d / "backup_status.json")
    monkeypatch.setattr(run_task, "STAGE", d / "run_stage.json")
    monkeypatch.setattr(run_task, "SCAN_LOCK", d / "scan.lock")
    monkeypatch.setattr(run_task, "MEMORY_LOG", d / "memory.log")
    monkeypatch.setattr(run_task, "PROGRESS", d / "scan_progress.json")
    monkeypatch.setattr(taskq, "LOCK", d / "taskq.lock")
