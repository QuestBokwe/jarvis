import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import applied  # noqa: E402

ID = "acme-secintern-261128"


def packet(base, name, app_id=ID):
    d = base / name
    d.mkdir(parents=True)
    (d / "job.md").write_text(f"# x\n\nTracker id: {app_id}\n", encoding="utf-8")
    return d


def setup(tmp_path, monkeypatch):
    apps = tmp_path / "applications"
    monkeypatch.setattr(applied, "APPS", apps)
    packet(apps / "internships", "Acme - Security Intern")
    return apps


def test_kind_of():
    assert applied.kind_of("Cybersecurity Intern - Summer 2027") == "internships"
    assert applied.kind_of("Cybersecurity Internship") == "internships"
    assert applied.kind_of("IT Co-op Spring 2027") == "internships"
    assert applied.kind_of("SOC Analyst I") == "jobs"
    assert applied.kind_of("International Help Desk Technician") == "jobs"  # 'intern' inside a word does not count


def test_moves_into_its_kinds_applied_folder(tmp_path, monkeypatch):
    apps = setup(tmp_path, monkeypatch)
    dest = applied.file_packet(ID)
    assert dest == apps / "internships" / "applied" / "Acme - Security Intern"
    assert applied.file_packet(ID) is None
    assert applied.find(ID) == dest


def test_job_packet_goes_to_jobs_applied(tmp_path, monkeypatch):
    apps = tmp_path / "applications"
    monkeypatch.setattr(applied, "APPS", apps)
    packet(apps / "jobs", "Acme - SOC Analyst I", "acme-soc1-261129")
    assert applied.file_packet("acme-soc1-261129") == apps / "jobs" / "applied" / "Acme - SOC Analyst I"


def test_unknown_id_and_folders_are_not_packets(tmp_path, monkeypatch):
    apps = setup(tmp_path, monkeypatch)
    assert applied.file_packet("nope-261128") is None
    applied.file_packet(ID)
    names = {d.name for d in applied.packet_dirs()}
    assert not names & {"applied", "internships", "jobs"}


def test_migrate_old_flat_layout(tmp_path, monkeypatch):
    apps = tmp_path / "applications"
    monkeypatch.setattr(applied, "APPS", apps)
    packet(apps, "Acme - Security Intern", "a-1")
    packet(apps, "Acme - SOC Analyst I", "a-2")
    packet(apps / "applied", "Beta - IT Intern (Summer 2027)", "a-3")
    applied.migrate()
    assert (apps / "internships" / "Acme - Security Intern").is_dir()
    assert (apps / "jobs" / "Acme - SOC Analyst I").is_dir()
    assert (apps / "internships" / "applied" / "Beta - IT Intern (Summer 2027)").is_dir()
    assert not (apps / "applied").exists()
    assert (apps / "jobs" / "applied").is_dir()


def test_prepared_is_not_applied():
    assert "prepared" not in applied.APPLIED and "interview" in applied.APPLIED
