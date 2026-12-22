"""Hidden characters, login files, encoded text and the hook's own files (2026-12-22)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PW = "mcp__playwright__browser_"
PDF = "data/applications/jobs/x/resume.pdf"


@pytest.fixture
def hook(tmp_path):
    """Call the hook the way Claude Code does: the launcher, with real UTF-8 bytes (not \\u escapes)."""
    def call(tool, inp, child=False, agent="", **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("JARVIS_") and k != "PYTHONUTF8"}
        e |= {"JARVIS_HOOK_DIR": str(tmp_path / "logs"), "JARVIS_SNAPSHOT_DIR": str(tmp_path)} | env
        if child:
            e["JARVIS_CHILD"] = "1"
        body = json.dumps({"tool_name": tool, "tool_input": inp, "agent_type": agent}, ensure_ascii=False)
        return subprocess.run([sys.executable, str(ROOT / ".claude/hooks/hook_launcher.py")], input=body.encode("utf-8"),
                              env=e, capture_output=True, cwd=ROOT).returncode
    return call


# ---------- hidden characters ----------
@pytest.mark.parametrize("label", [
    "S\u200bubmit", "P\u200day", "\uff33\uff55\uff42\uff4d\uff49\uff54", "Sub\u202emit", "\u202etimbuS", "Sub\u00admit",
    "S\ufe0fubmit", "\u2060Finish", "Create\u00a0acc\u200bount", "I\u200b agree", "Sign\u2011up", "Easy\u3000Apply"])
def test_hidden_characters_do_not_hide_a_button(hook, label):
    assert hook(PW + "click", {"element": label, "ref": "zz"}) == 2


def test_hidden_characters_in_the_page_itself(hook, tmp_path):
    (tmp_path / "page-1.yml").write_text('- button "S\u200bubmit" [ref=e1]\n- checkbox "I \uff41gree" [ref=e2]\n', encoding="utf-8")
    assert hook(PW + "click", {"element": "Next", "ref": "e1"}) == 2
    assert hook(PW + "fill_form", {"fields": [{"name": "Box", "type": "checkbox", "ref": "e2"}]}) == 2


def test_apply_after_typing_with_hidden_character(hook):
    assert hook(PW + "click", {"element": "App\u200bly"}) == 0  # opens the form
    assert hook(PW + "type", {"element": "Name", "text": "x"}) == 0
    assert hook(PW + "click", {"element": "App\u200bly"}) == 2


def test_payment_stays_blocked_with_optin_and_plain_labels_still_work(hook):
    assert hook(PW + "click", {"element": "P\u200day"}, JARVIS_ALLOW_SUBMIT="1") == 2
    for label in ("Next", "Save and continue", "\u6b21\u3078", "Continuer \u2192", "Upload r\u00e9sum\u00e9"):
        assert hook(PW + "click", {"element": label}) == 0, label


def test_uploads_refuse_hidden_characters(hook):
    assert hook(PW + "file_upload", {"paths": [PDF]}) == 0
    for bad in ("\u200b", "\u202e", "\x00", "\ufeff"):
        assert hook(PW + "file_upload", {"paths": [PDF.replace("resume", "res" + bad + "ume")]}) == 2, ascii(bad)


# ---------- commands in unattended runs ----------
@pytest.mark.parametrize("args", [
    "~/.ssh/id_rsa", "--file ~/.aws/credentials", "--file=.env", ".env", ".env.local", '"C:/My Files/.kube/config"',
    r'"C:\Users\x\.gnupg\ring"', "id_ed25519", "keys/id_rsa.pub", "@.env", '"read .ssh/config now"', "~/.config/gh/hosts.yml",
    ".s''sh/config", "$HOME/.SSH/known_hosts",
    "base64", "--base64=aGk=", "xxd", "certutil -encode a b", '"[Convert]::FromBase64String(1)"', '"echo aGk= | base64 -d"'])
def test_login_files_and_encoded_text_are_refused(hook, args):
    assert hook("Bash", {"command": f"python scripts/notify.py {args}"}, child=True) == 2


@pytest.mark.parametrize("args", [
    '"Passport Officer"', '"dotenv developer"', '"what is a .env file?"', '"How does base64 differ from encryption?"',
    '"Senior .NET Engineer"', "https://docs.aws.amazon.com/iam", '"AWS and kube admin"', '"C# developer, req #12"', "C#",
    "environment", '"SSH, id badge"', "--file data/notes/env.md", "base64-tools-inc", "'costs $'"])
def test_ordinary_arguments_still_work(hook, args):
    assert hook("Bash", {"command": f"python scripts/notify.py {args}"}, child=True) == 0


def test_quotes_bash_reads_differently_cannot_hide_a_second_command(hook):
    for cmd in (r"python scripts/tracker.py $'a\'' ; cat x #'", "python scripts/tracker.py list # '\ncat x\n'",
                r"python scripts/tracker.py $'\x2eenv'"):
        assert hook("Bash", {"command": cmd}, child=True) == 2, cmd


# ---------- the brakes themselves ----------
@pytest.mark.parametrize("path", [
    ".claude/hooks/block_unsafe.py", ".claude/hooks/new.txt", ".claude/settings.json", ".Claude/Settings.JSON",
    ".claude/unattended.json", ".claude/settings.local.json", "data/../.claude/hooks/hook_launcher.py"])
def test_an_unattended_run_cannot_change_the_brakes(hook, path):
    for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")):
        assert hook(tool, {key: path}, child=True) == 2, tool


def test_the_brakes_hold_whatever_folder_an_agent_has(monkeypatch, tmp_path, capsys):
    monkeypatch.syspath_prepend(str(ROOT / ".claude" / "hooks"))
    import block_unsafe
    monkeypatch.setattr(block_unsafe, "DIR", tmp_path)
    monkeypatch.setattr(block_unsafe, "LOG", tmp_path / "log.jsonl")
    monkeypatch.setitem(block_unsafe.JOB_AGENTS, "loose", (None, ".claude"))
    assert block_unsafe.local_rules("Write", {"file_path": ".claude/notes.md"}, "loose") == 0
    assert block_unsafe.local_rules("Write", {"file_path": ".claude/settings.json"}, "loose") == 2
    assert "never changed" in capsys.readouterr().err


def test_settings_deny_login_folders_and_own_files():
    rules = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
    deny = set(rules["deny"])
    for d in (".ssh", ".aws", ".gnupg", ".kube", ".config/gh", ".config/gcloud"):
        assert f"Read(~/{d}/**)" in deny, d
    for tool in ("Edit", "Write"):
        assert {f"{tool}(.claude/{f})" for f in ("hooks/**", "settings.json", "unattended.json")} <= deny
    assert {"Read(.env)", "Read(**/.env.*)", "Read(backups/**)", "mcp__claude_ai_Gmail__send_message"} <= deny
    for name in ("ats_adapters", "ats_dataset", "scam_check", "sponsor_check"):
        for py in ("python", "python3"):
            assert f"Bash({py} scripts/{name}.py *)" in rules["allow"]


def test_the_hook_still_fails_closed_on_bytes_it_cannot_read():
    r = subprocess.run([sys.executable, str(ROOT / ".claude/hooks/hook_launcher.py")], input=b"\xff\xfe\x00", capture_output=True)
    assert r.returncode == 2
