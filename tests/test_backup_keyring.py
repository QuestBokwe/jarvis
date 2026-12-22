"""The backup passphrase in the system keyring, with .env as the way out. A fake keyring only, never the real one."""
import sys
import tomllib
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import backup  # noqa: E402

NEW, OLD = "correct horse = battery", "an older passphrase"
KEY = (backup.KEYRING_SERVICE, backup.KEYRING_USER)


class Fake(types.ModuleType):
    """Stands in for the keyring package. `broken` names the calls that raise, `noop` keeps nothing it is given."""
    def __init__(self, stored=None, broken=(), noop=False):
        super().__init__("keyring")
        self.kept, self.broken, self.noop = ({KEY: stored} if stored else {}), broken, noop

    def _call(self, name):
        if name in self.broken:
            raise RuntimeError("the keyring is locked")

    def get_password(self, service, user):
        self._call("get")
        return self.kept.get((service, user))

    def set_password(self, service, user, phrase):
        self._call("set")
        if not self.noop:
            self.kept[(service, user)] = phrase

    def delete_password(self, service, user):
        self._call("delete")
        if (service, user) not in self.kept:
            raise RuntimeError("no such password")
        del self.kept[(service, user)]


@pytest.fixture
def use(monkeypatch):
    def put(fake):  # None makes `import keyring` raise ImportError
        monkeypatch.setitem(sys.modules, "keyring", fake)
        return fake
    put(None)
    return put


@pytest.fixture
def env(tmp_path, monkeypatch, use):
    f = tmp_path / "jarvis" / ".env"
    f.parent.mkdir()
    monkeypatch.setattr(backup, "ROOT", f.parent)
    monkeypatch.setattr(backup, "DEST", f.parent / "backups")
    monkeypatch.setattr(backup, "ENV", f)
    return f


@pytest.fixture
def setup(env, tmp_path, monkeypatch):
    """Runs setup() with typed answers. The backup it starts afterwards is only recorded."""
    ran = []
    monkeypatch.setattr(backup.sys, "stdin", types.SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda *_: str(tmp_path / "cloud"))
    monkeypatch.setattr(backup.getpass, "getpass", lambda *_: NEW)
    monkeypatch.setattr(backup, "main", lambda label="": ran.append(label) or 0)
    return types.SimpleNamespace(run=backup.setup, ran=ran, folder=tmp_path / "cloud")


def test_store_and_read(use):
    fake = use(Fake())
    assert backup._keyring_get() is None
    assert backup._keyring_set(NEW) is True and backup._keyring_get() == NEW and fake.kept == {KEY: NEW}


@pytest.mark.parametrize("fake", [None, Fake(broken=("get", "set", "delete"))])
def test_missing_or_broken_keyring_never_raises(use, fake):
    use(fake)
    assert backup._keyring_get() is None and backup._keyring_set(NEW) is False


def test_a_keyring_that_keeps_nothing_or_cannot_be_read_back_is_not_success(use):
    for fake in (Fake(noop=True), Fake(stored=OLD, noop=True), Fake(broken=("get",))):
        use(fake)
        assert backup._keyring_set(NEW) is False


def test_offsite_reads_the_keyring_first_then_env(use, env, tmp_path):
    env.write_text(f"BACKUP_COPY_DIR={tmp_path}\nBACKUP_PASSPHRASE={OLD}\n", encoding="utf-8")
    for fake, phrase in ((Fake(stored=NEW), NEW), (Fake(), OLD), (None, OLD), (Fake(broken=("get",)), OLD)):
        use(fake)
        assert backup.offsite() == (tmp_path, phrase)
    env.write_text(f"BACKUP_COPY_DIR={tmp_path}\n", encoding="utf-8")
    assert backup.offsite() == (None, "")
    use(Fake(stored=NEW))
    assert backup.offsite() == (tmp_path, NEW)
    env.write_text("", encoding="utf-8")
    assert backup.offsite() == (None, "")


def test_setup_keeps_the_passphrase_out_of_env(use, env, setup, capsys):
    fake = use(Fake(stored=OLD))
    env.write_text(f"# my keys\nTOKEN=a=b\n\nBACKUP_PASSPHRASE={OLD}\n BACKUP_PASSPHRASE = {OLD}\n"
                   "BACKUP_COPY_DIR=old\nOTHER=1\n", encoding="utf-8")
    assert setup.run() == 0 and setup.ran == ["offsite"]
    assert env.read_text(encoding="utf-8") == f"# my keys\nTOKEN=a=b\n\nOTHER=1\nBACKUP_COPY_DIR={setup.folder}\n"
    assert fake.kept == {KEY: NEW} and backup.offsite() == (setup.folder, NEW)
    said = capsys.readouterr().out
    assert "system keyring, not in .env" in said and "WARNING" not in said and NEW not in said


@pytest.mark.parametrize("fake", [None, Fake(noop=True), Fake(broken=("set",)), Fake(broken=("get", "set", "delete"))])
def test_setup_falls_back_to_env_with_a_warning(use, env, setup, capsys, fake):
    use(fake)
    env.write_text(f"TOKEN=x\nBACKUP_PASSPHRASE={OLD}\n", encoding="utf-8")
    assert setup.run() == 0
    assert env.read_text(encoding="utf-8") == f"TOKEN=x\nBACKUP_COPY_DIR={setup.folder}\nBACKUP_PASSPHRASE={NEW}\n"
    assert backup.offsite() == (setup.folder, NEW)
    said = capsys.readouterr().out
    assert "WARNING" in said and "plain text" in said and NEW not in said
    assert ("could not be read" in said) == bool(fake and "get" in fake.broken)


def test_fallback_removes_an_older_passphrase_from_the_keyring(use, env, setup):
    fake = use(Fake(stored=OLD, broken=("set",)))
    assert setup.run() == 0
    assert fake.kept == {} and backup.offsite() == (setup.folder, NEW)


def test_setup_stops_when_the_older_passphrase_cannot_be_removed(use, env, setup):
    use(Fake(stored=OLD, broken=("set", "delete")))
    before = f"TOKEN=x\nBACKUP_COPY_DIR={setup.folder}\n"
    env.write_text(before, encoding="utf-8")
    with pytest.raises(SystemExit, match="Nothing saved"):
        setup.run()
    assert env.read_text(encoding="utf-8") == before and setup.ran == [] and backup.offsite() == (setup.folder, OLD)


def test_a_locked_keyring_is_reported_not_taken_for_never_set_up(use, env, tmp_path, monkeypatch, capsys):
    made = tmp_path / "jarvis-1.zip"
    made.write_bytes(b"zip")
    monkeypatch.setattr(backup, "make", lambda label="": (made, 1))
    monkeypatch.setattr(backup, "verify", lambda z=None: ([], "ok"))
    use(Fake(stored=NEW, broken=("get",)))
    env.write_text(f"BACKUP_COPY_DIR={tmp_path}\n", encoding="utf-8")
    assert backup.main() == 1
    assert "ENCRYPTED COPY FAILED" in capsys.readouterr().out and "no passphrase" in backup.status()["copy_error"]
    env.write_text("", encoding="utf-8")
    assert backup.main() == 0 and "No copy outside this PC yet" in capsys.readouterr().out


def test_keyring_and_rapidfuzz_stay_optional():
    p = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert p["optional-dependencies"] == {"keyring": ["keyring>=25"], "matching": ["rapidfuzz>=3"]}
    assert not any(d.startswith(("keyring", "rapidfuzz")) for d in p["dependencies"])
