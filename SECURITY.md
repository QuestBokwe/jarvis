# Security

Jarvis lets an AI agent read untrusted text (job posts, emails, web pages) while it holds your resume and can use tools. This page says what it defends against, how, and where the limits are.

## Report a problem
Use **Report a vulnerability** on the repository's Security tab. If it is not there, open an issue that asks for a private contact and leave the details out. Only the latest `main` is supported.

## Trust boundaries
| Trusted | Not trusted |
|---|---|
| What you type, and the files you edit | Job posts, emails, web pages, attachments |
| The code in this repository | Anything a tool or MCP server returns, page labels and button names included |

## Threats and controls
| Threat | Control | Where |
|---|---|---|
| Prompt injection makes the agent send, submit, pay, share or delete | A hook outside the model checks each MCP tool call. Unknown tools need a level that is off by default | `.claude/hooks/block_unsafe.py` |
| The hook crashes and stops protecting | The launcher turns any error into exit code 2, which blocks. Unattended runs refuse to start if the hook does not start and answer correctly | `hook_launcher.py`, `jarvis_run.py` |
| A page hides a Submit button behind a harmless description | The click target is looked up by its reference in the newest page snapshot | `resolve_ref` |
| A page hides a word with invisible, full-width or reversed characters | Labels are made plain (Unicode NFKC, invisible characters removed) before they are checked. Upload paths with such characters are refused | `_normalize`, `bad_upload` |
| A page asks for a private file | Uploads: only PDF, DOCX and TXT from the packet and resume folders. `..`, links and alternate data streams are resolved or refused | `bad_upload` |
| An unattended run executes something else | One Jarvis script per command: no chaining, pipes, redirects or substitution. Writes only in `data/`, never the resume, profile or databases | `local_rules` |
| An unattended run hands a script a login file or hidden text | Commands that name `.ssh`, `.aws`, `.gnupg`, `.kube`, `.env` or private key files, or an encoding tool, are refused | `key_or_code` |
| A run weakens its own brakes | The hook, `settings.json` and `unattended.json` cannot be written in an unattended run, and deny rules cover Claude's file tools in a chat | `local_rules`, `.claude/settings.json` |
| A scan agent does more than its job | Each scan agent has its own script list and write folder | `JOB_AGENTS` |
| Secrets are read or committed | Read rules deny `.env`, `.env.*`, the browser profile, backups, and login folders in your home folder (`.ssh`, `.aws`, `.gnupg`, `.kube`, `.config/gh`, `.config/gcloud`). Git ignores the project's own, and CI scans the history for secrets | `.claude/settings.json`, `tests.yml` |
| A stolen backup | The optional off-PC copy uses GnuPG: AES-256, SHA-512 key derivation. It is decrypted and compared before it is kept. Zips leave out `.env` files and the browser profile | `scripts/backup.py` |
| The backup passphrase is read from disk | With the optional `keyring` package, `jarvis backup setup` keeps it in the system keyring and out of `.env` | `scripts/backup.py` |
| A fake recruiter | Fixed rules flag payment, chat-only interviews, early requests for ID or bank details, and look-alike senders, and quote the line. Offline. A low score means no rule matched, not that it is safe | `scripts/scam_check.py` |
| An outside job dataset sends something bad | Runs only when you call it. HTTPS from listed hosts and paths, every redirect checked again, a size limit, and records are printed as untrusted data | `scripts/ats_dataset.py` |

Every hook decision goes to `logs/hook_decisions.jsonl`, which rotates at 2 MB. Typed text and field values are never logged. Button labels and the first 60 characters of page addresses are.

**Checked:** Claude Code merges the hooks in `settings.json` and `unattended.json`. A live unattended run on 2026-12-21 (Claude Code 2.1.353) blocked both a test MCP tool and a chained shell command. `unattended.json` also covers MCP tools by itself, in case that changes.

## Known limits
- **Reading is broad.** Outside the denied paths, Claude can read files your account can read, and it can open web addresses. A successful injection could try to leak text that way. Use a separate account or machine if that matters to you.
- **Deny rules cover Claude's file tools.** They are not an operating system sandbox: any program you run can still read those files.
- **`python` must be on PATH.** Claude Code only treats exit code 2 as "blocked", so a hook that cannot start does not block. `jarvis check` reports this and unattended runs refuse to start, but an interactive chat does not check. On macOS and Linux, use a virtual environment.
- **In a chat, you approve shell commands and file edits.** The command and file rules apply to unattended runs only.
- **`JARVIS_ALLOW_SUBMIT=1` and `JARVIS_MAX_LEVEL=3` loosen the hook** for one supervised session. Payments, account creation, consent, email sending and page JavaScript stay blocked.
- **Button checks match English words.** Look-alike letters from another alphabet (a Cyrillic letter in "Submit") are not caught.
- **The login-file check reads names, not intent.** It is a second layer: a wildcard or an unusual spelling can get past it. Writing `~/.ssh/config` in a note is refused too.
- **Without `keyring`, `BACKUP_PASSPHRASE` is plain text in `.env`.** Install it with `pip install -e ".[keyring]"`, then run `jarvis backup setup` again. If the keyring does not work, setup says so and uses `.env`. Any program running as you may be able to ask the keyring too. Local zips in `backups/` are not encrypted.

## Optional: an operating system sandbox
The hook and rules limit Claude's tools, not the programs they start. For a limit the operating system enforces, run Claude Code inside [`@anthropic-ai/sandbox-runtime`](https://github.com/anthropics/sandbox-runtime) (`srt`), which restricts files and network for a whole process. On Windows, use it inside WSL2. Jarvis does not install, configure or test it: read its own documentation, and allow only the Jarvis folder and the sites you need.

## Not goals
Protecting a computer that is already compromised, or stopping its owner from changing the rules.
