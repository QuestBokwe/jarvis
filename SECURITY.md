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
| A page asks for a private file | Uploads: only PDF, DOCX and TXT from the packet and resume folders. `..`, links and alternate data streams are resolved or refused | `bad_upload` |
| An unattended run executes something else | One Jarvis script per command: no chaining, pipes, redirects or substitution. Writes only in `data/`, never the resume, profile or databases | `local_rules` |
| A scan agent does more than its job | Each scan agent has its own script list and write folder | `JOB_AGENTS` |
| Secrets are read or committed | Read rules deny `.env`, `.env.*`, the browser profile and backups. Git ignores them, and CI scans the history for secrets | `.claude/settings.json`, `tests.yml` |
| A stolen backup | The optional off-PC copy uses GnuPG: AES-256, SHA-512 key derivation. It is decrypted and compared before it is kept. Zips leave out `.env` files and the browser profile | `scripts/backup.py` |

Every hook decision goes to `logs/hook_decisions.jsonl`, which rotates at 2 MB. Typed text and field values are never logged. Button labels and the first 60 characters of page addresses are.

**Checked:** Claude Code merges the hooks in `settings.json` and `unattended.json`. A live unattended run on 2026-12-21 (Claude Code 2.1.353) blocked both a test MCP tool and a chained shell command. `unattended.json` also covers MCP tools by itself, in case that changes.

## Known limits
- **Reading is broad.** Outside the denied paths, Claude can read files your account can read, and it can open web addresses. A successful injection could try to leak text that way. Use a separate account or machine if that matters to you.
- **Deny rules cover Claude's file tools.** They are not an operating system sandbox: any program you run can still read those files.
- **`python` must be on PATH.** Claude Code only treats exit code 2 as "blocked", so a hook that cannot start does not block. `jarvis check` reports this and unattended runs refuse to start, but an interactive chat does not check. On macOS and Linux, use a virtual environment.
- **In a chat, you approve shell commands and file edits.** The command and file rules apply to unattended runs only.
- **`JARVIS_ALLOW_SUBMIT=1` and `JARVIS_MAX_LEVEL=3` loosen the hook** for one supervised session. Payments, account creation, consent, email sending and page JavaScript stay blocked.
- **Button checks match English words.**
- **`BACKUP_PASSPHRASE` is plain text in `.env`.** Local zips in `backups/` are not encrypted. Support for the system keyring is planned.

## Not goals
Protecting a computer that is already compromised, or stopping its owner from changing the rules.
