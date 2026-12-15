"""Tests never write to the real source log, answer bank, backup status or run stage."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

# A fresh clone has no data/ folder. Seed it from examples/data; existing files are never overwritten.
_ROOT = Path(__file__).resolve().parent.parent
for _src in (_ROOT / "examples" / "data").rglob("*"):
    _dst = _ROOT / "data" / _src.relative_to(_ROOT / "examples" / "data")
    if _src.is_file() and not _dst.exists():
        _dst.parent.mkdir(parents=True, exist_ok=True)
        _dst.write_bytes(_src.read_bytes())


@pytest.fixture(autouse=True)
def _no_real_files(tmp_path_factory, monkeypatch):
    import answers
    import backup
    import run_task
    import source_health
    d = tmp_path_factory.mktemp("state")
    monkeypatch.setattr(source_health, "RUNS", d / "scout_runs")
    monkeypatch.setattr(answers, "FILE", d / "answers.json")
    monkeypatch.setattr(backup, "STATUS", d / "backup_status.json")
    monkeypatch.setattr(run_task, "STAGE", d / "run_stage.json")
