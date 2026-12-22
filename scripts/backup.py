#!/usr/bin/env python3
"""Dated zip backup of the whole project into backups/. Keeps the newest 10.

  python scripts/backup.py [label]      make one (Windows runs `weekly` on Sundays)
  python scripts/backup.py verify       prove the newest one works: unpack it to a temp folder and use it
  python scripts/backup.py setup        the user runs this once, for an encrypted copy off this PC
  python scripts/backup.py decrypt <file.zip.gpg> <output.zip>      get a copy back (asks for the passphrase)

The zips hold personal data: keep the folder private. The off-PC copy is locked with AES-256 (GnuPG)
before it leaves backups/. Without the passphrase nobody can open it, the user included, so it must also be
written down somewhere that is not this PC. Setup keeps it in the system keyring when the optional `keyring`
package is there (pip install -e ".[keyring]"), else as plain text in .env.
"""
import getpass
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "backups"
ENV = ROOT / ".env"
STATUS = ROOT / "logs" / "backup_status.json"
# .browser-profile holds live website logins (cookies): never copied into a zip (2026-12-14).
SKIP_DIRS = {"backups", "__pycache__", ".git", "node_modules", ".browser-profile", ".playwright-mcp", ".pytest_cache",
             ".venv", "venv", "build", "dist"}
KEEP = 10
KEEP_OFF = 4  # encrypted copies kept in the cloud or USB folder
DBS = ("data/tracker.db", "data/runs.db", "data/memory/memory.db")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEYRING_SERVICE = "jarvis-job-assistant"
KEYRING_USER = "backup_passphrase"


def newest():
    z = sorted(DEST.glob("jarvis-*.zip"), key=lambda f: f.stat().st_mtime)
    return z[-1] if z else None


def age_days():
    """Days since the newest backup, or None when there is none."""
    z = newest()
    return (datetime.now() - datetime.fromtimestamp(z.stat().st_mtime)).days if z else None


def status():
    try:
        return json.loads(STATUS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _note(**kw):
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps(status() | kw, indent=1), encoding="utf-8")


def _add_db(z, path, rel):
    """A database may be in the middle of a write, so it is copied through SQLite, not as a raw file."""
    with tempfile.TemporaryDirectory() as d:
        copy = Path(d) / "copy.db"
        src, dst = sqlite3.connect(path, timeout=20), sqlite3.connect(copy)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        z.write(copy, rel)


def make(label=""):
    """-> (zip path, number of files). Raises when the zip does not read back."""
    DEST.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out, n = DEST / f"jarvis-{stamp}{'-' + label if label else ''}.zip", 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(ROOT.rglob("*")):
            rel = p.relative_to(ROOT)
            if any(part in SKIP_DIRS for part in rel.parts) or not p.is_file():
                continue
            low = rel.name.lower()  # Windows ignores case
            if low == ".env" or (low.startswith(".env.") and low != ".env.example"):
                continue  # .env.local and the like hold keys too; .env.example is only the template
            if rel.name.startswith("bridge.log") or rel.name.endswith((".db-wal", ".db-shm", ".lock")):
                continue  # secrets never go into backups (bridge.log held the bot token until 2026-12-01)
            try:
                if p.suffix == ".db":
                    _add_db(z, p, rel.as_posix())
                else:
                    z.write(p, rel.as_posix())
            except FileNotFoundError:  # a running scan removed it meanwhile
                continue
            except sqlite3.DatabaseError:
                z.write(p, rel.as_posix())  # keep the raw bytes; verify() will report it
            n += 1
    with zipfile.ZipFile(out) as z:
        bad = z.testzip()
    if bad:
        raise RuntimeError(f"BACKUP CORRUPT at {bad}")
    for f in sorted(DEST.glob("jarvis-*.zip"), key=lambda f: f.stat().st_mtime)[:-KEEP]:
        try:
            f.unlink()
        except OSError:
            pass
    return out, n


def _expected(rel, zip_path):
    """Should this database be in the backup? A new user has none yet, and that is fine (2026-12-18). One that is
    on disk now, or was in an earlier backup, must be there: a database that vanished is still reported."""
    zips = sorted(DEST.glob("jarvis-*.zip"), key=lambda f: f.stat().st_mtime)
    if (not zips or zips[-1] == zip_path) and (ROOT / rel).exists():
        return True
    for z in zips:
        if z == zip_path:
            break
        try:
            with zipfile.ZipFile(z) as old:
                if rel in old.namelist():
                    return True
        except (OSError, zipfile.BadZipFile):
            continue
    return False


def verify(zip_path=None):
    """Recovery drill: unpack to a temp folder and really use it. -> (problems, sentence)."""
    zip_path = Path(zip_path) if zip_path else newest()
    if not zip_path:
        return ["there is no backup to test"], ""
    bad, counts = [], []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        root = Path(d)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(root)
        for rel in DBS:
            f = root / rel
            if not f.exists():
                if _expected(rel, zip_path):
                    bad.append(f"{rel} is missing")
                continue
            try:
                c = sqlite3.connect(f)
                try:
                    ok = c.execute("PRAGMA integrity_check").fetchone()[0]
                    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
                    if ok != "ok" or not tables:
                        bad.append(f"{rel} is damaged")
                    elif rel == DBS[0]:
                        counts.append(f"{c.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]} jobs")
                finally:
                    c.close()
            except sqlite3.DatabaseError as e:
                bad.append(f"{rel} does not open ({e})")
        for rel in ("data/master_resume.md", "data/profile.json", "CLAUDE.md", "scripts/tracker.py"):
            if not (root / rel).exists():
                bad.append(f"{rel} is missing")
        env = {k: v for k, v in os.environ.items() if not k.startswith("JARVIS_")}
        for script, args in (("packet_audit.py", []), ("memory.py", ["context"])):  # the restored copy runs itself
            if not (root / "scripts" / script).exists():
                bad.append(f"scripts/{script} is missing")
                continue
            p = subprocess.run([sys.executable, str(root / "scripts" / script), *args], cwd=root, env=env,
                               capture_output=True, timeout=120, creationflags=NO_WINDOW)
            if p.returncode != 0:
                last = p.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
                bad.append(f"{script} does not run from the copy: {' '.join(last)[:120]}")
            elif script == "packet_audit.py":
                counts.append(p.stdout.decode("utf-8", "replace").split(":")[0].strip())
    _note(verified=datetime.now().isoformat(timespec="seconds"), verified_file=zip_path.name, problems=bad)
    return bad, f"{zip_path.name} restores: {', '.join(counts)}"


# ---------- encrypted copy off this PC ----------
def _env():
    out = {}
    try:
        for ln in ENV.read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def _keyring_get():
    """The passphrase in the system keyring, or None (not stored, `keyring` not installed, or it does not answer)."""
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, KEYRING_USER) or None
    except Exception:  # every system has its own keyring errors, and .env is the way out of all of them
        return None


def _keyring_set(phrase):
    """True only when the keyring gives the same passphrase back: some backends accept it and keep nothing."""
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, KEYRING_USER, phrase)
    except Exception:
        return False
    return _keyring_get() == phrase


def _keyring_clear():
    """Remove an older passphrase. -> True: none left, False: it is still there, None: the keyring could not be read."""
    try:
        import keyring
    except Exception:
        return True
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:  # also raised when there was nothing to delete, so look below
        pass
    try:
        return not keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:
        return None


def offsite():
    """-> (folder, passphrase), or (None, '') until the user has run setup. The keyring wins over .env."""
    e = _env()
    folder = e.get("BACKUP_COPY_DIR")
    phrase = (_keyring_get() or e.get("BACKUP_PASSPHRASE", "")) if folder else ""
    return (Path(folder), phrase) if phrase else (None, "")


def _gpg():
    for c in (r"C:\Program Files\GnuPG\bin\gpg.exe", r"C:\Program Files (x86)\GnuPG\bin\gpg.exe", shutil.which("gpg")):
        if c and Path(c).exists():
            return c
    raise RuntimeError("GnuPG is not installed")


def _run_gpg(args, passphrase, src, dst):
    """The passphrase goes in over stdin, never on the command line where other programs could read it."""
    gpg = _gpg()
    # gpg sees only relative names inside a temp folder: some Windows builds of gpg (the one on GitHub's runners)
    # read any "C:\..." or "C:/..." path as relative and fail (2026-12-16).
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:  # its own keyring leaves the user's keys alone
        work = Path(work)
        (work / "g").mkdir()
        shutil.copyfile(src, work / "in")
        base = [gpg, "--homedir", "g", "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback", "--passphrase-fd", "0"]
        try:
            p = subprocess.run(base + args + ["--output", "out", "in"], input=passphrase.encode("utf-8") + b"\n", cwd=work,
                               capture_output=True, timeout=300, creationflags=NO_WINDOW)
        finally:
            conf = Path(gpg).with_name("gpgconf" + Path(gpg).suffix)
            if conf.exists():
                subprocess.run([str(conf), "--homedir", "g", "--kill", "all"], cwd=work, capture_output=True, timeout=30,
                               creationflags=NO_WINDOW)
        if p.returncode != 0:
            raise RuntimeError("GnuPG failed: " + p.stderr.decode("utf-8", "replace").strip()[-200:])
        shutil.copyfile(work / "out", dst)


def encrypt(src, dst, passphrase):
    _run_gpg(["--symmetric", "--cipher-algo", "AES256", "--s2k-digest-algo", "SHA512", "--s2k-count", "65011712",
              "--no-symkey-cache"], passphrase, src, dst)


def decrypt(src, dst, passphrase):
    _run_gpg(["--decrypt", "--no-symkey-cache"], passphrase, src, dst)


def copy_off(zip_path, folder, passphrase):
    """Encrypt, prove it opens again and matches byte for byte, then place it in the folder. -> the new file."""
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / (zip_path.name + ".gpg")
    with tempfile.TemporaryDirectory() as d:
        locked, back = Path(d) / "a.gpg", Path(d) / "a.zip"
        encrypt(zip_path, locked, passphrase)
        decrypt(locked, back, passphrase)
        if back.read_bytes() != zip_path.read_bytes():
            raise RuntimeError("the encrypted copy does not match")
        shutil.copyfile(locked, out.with_suffix(".part"))
        out.with_suffix(".part").replace(out)
    for f in sorted(folder.glob("jarvis-*.zip.gpg"), key=lambda f: f.stat().st_mtime)[:-KEEP_OFF]:
        f.unlink(missing_ok=True)
    _note(copied=datetime.now().isoformat(timespec="seconds"), copy=str(out), copy_error="")
    return out


def setup():
    if not sys.stdin or not sys.stdin.isatty():
        sys.exit("Run this yourself in a terminal. It will not take a passphrase from a script or from Jarvis.")
    default = Path(os.environ.get("OneDrive") or Path.home() / "OneDrive") / "Jarvis-backup"
    folder = input(f"Folder for the encrypted copy (Enter = {default}): ").strip().strip('"') or str(default)
    if Path(folder).resolve().is_relative_to(ROOT):
        sys.exit("Pick a folder outside jarvis, or the copy dies with it.")
    one = getpass.getpass("New passphrase, 12+ characters (hidden): ")
    if len(one) < 12 or one != one.strip() or one != getpass.getpass("Again: "):
        sys.exit("Too short, starts or ends with a space, or the two do not match. Nothing saved.")
    keep = [ln for ln in (ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else [])
            if ln.split("=", 1)[0].strip() not in ("BACKUP_PASSPHRASE", "BACKUP_COPY_DIR")]
    new = [f"BACKUP_COPY_DIR={folder}"]
    if _keyring_set(one):
        where = "The passphrase is in your system keyring, not in .env."
    else:
        left = _keyring_clear()  # an older passphrase in the keyring would win over the new one in .env
        if left is False:
            sys.exit(f"Your system keyring did not take the new passphrase and still holds an older one, which would be used "
                     f"instead. Delete the entry '{KEYRING_SERVICE}' there, then run setup again. Nothing saved.")
        new.append(f"BACKUP_PASSPHRASE={one}")
        where = ("WARNING: the system keyring is not available, so the passphrase is in .env as plain text. "
                 "To use the keyring: pip install -e \".[keyring]\", then run setup again.")
        if left is None:
            where += (f"\nThe keyring could not be read. If it holds an older '{KEYRING_SERVICE}' entry, delete it, "
                      "or that one is used once the keyring works again.")
    ENV.write_text("\n".join(keep + new) + "\n", encoding="utf-8")
    print(f"Saved. {where}\nNow write the passphrase on paper or in your password manager. If this PC dies, "
          "that note is the only way back in.")
    return main("offsite")


def main(label=""):
    out, n = make(label)
    print(f"{out.name}: {n} files, {out.stat().st_size // 1024} KB, verified")
    rc = 0
    bad, said = verify(out)
    print("RESTORE TEST FAILED: " + "; ".join(bad) if bad else "Restore test passed. " + said)
    rc = 1 if bad else 0
    folder, phrase = offsite()
    if folder:
        try:
            print(f"Encrypted copy: {copy_off(out, folder, phrase)}")
        except Exception as e:
            _note(copy_error=f"{type(e).__name__}: {e}"[:200])
            print(f"ENCRYPTED COPY FAILED: {e}")
            rc = 1
    elif _env().get("BACKUP_COPY_DIR"):  # set up, but a locked or missing keyring must not look like "never set up"
        why = "no passphrase in the system keyring or .env. Run: python scripts/backup.py setup"
        _note(copy_error=why)
        print(f"ENCRYPTED COPY FAILED: {why}")
        rc = 1
    else:
        print("No copy outside this PC yet. The user can set one up: python scripts/backup.py setup")
    if label == "weekly":  # the Windows task: clean up right after a good backup
        import tidy
        print("\n".join(tidy.tidy()))
    return rc


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["verify"]:
        problems, text = verify(a[1] if len(a) > 1 else None)
        print("RESTORE TEST FAILED: " + "; ".join(problems) if problems else "Restore test passed. " + text)
        sys.exit(1 if problems else 0)
    if a[:1] == ["setup"]:
        sys.exit(setup())
    if a[:1] == ["decrypt"]:
        if len(a) != 3 or Path(a[2]).exists():
            sys.exit("Usage: python scripts/backup.py decrypt <file.zip.gpg> <new output.zip>")
        decrypt(Path(a[1]), Path(a[2]), getpass.getpass("Passphrase (hidden): "))
        print(f"Unlocked to {a[2]}")
        sys.exit(0)
    sys.exit(main(a[0] if a else ""))
