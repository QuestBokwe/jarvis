# Contributing

1. Fork, clone, and use a virtual environment: `python -m venv .venv`, activate it, then `pip install -e .`
2. Make one change per pull request. If it fixes a bug, add a test that fails without the fix.
3. Before you push:
   ```
   jarvis test
   pip install ruff bandit
   ruff check .
   bandit -q -ll -r scripts .claude/hooks jarvis_cli.py
   ```
   `jarvis test` uses a clean copy, so it never touches your `data/`.

**Ground rules**
- Never commit personal data: `data/`, `my-resume/`, `.env`, logs or backups. Use made-up people in tests.
- Do not loosen the safety hook without a test and a reason in the pull request. Read [SECURITY.md](SECURITY.md) first.
- Jarvis works for any field and level. Avoid wording or rules that fit only one.
- Code that must be exact goes in `scripts/`. Steps for Claude go in `.claude/skills/`.
- Security problems: follow [SECURITY.md](SECURITY.md), not a public issue.
