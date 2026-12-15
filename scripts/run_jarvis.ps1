# Thin wrapper for Task Scheduler. All logic (logging, usage tracking, Telegram push) is in scripts\run_task.py.
# powershell -NoProfile -File scripts\run_jarvis.ps1 -Task brief
param(
  [ValidateSet("triage","scout","followups","digest","brief","weekly")]
  [string]$Task = "brief"
)
Set-Location (Split-Path -Parent $PSScriptRoot)
New-Item -ItemType Directory -Force -Path logs | Out-Null
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
python scripts\run_task.py $Task
exit $LASTEXITCODE
