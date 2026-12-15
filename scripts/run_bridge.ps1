# Keeps the Telegram bridge alive. Task Scheduler: trigger "At log on", run hidden.
Set-Location (Split-Path -Parent $PSScriptRoot)
New-Item -ItemType Directory -Force -Path logs | Out-Null
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
while ($true) {
  $out = 'logs\bridge.out.log'
  if ((Test-Path $out) -and (Get-Item $out).Length -gt 2MB) { Move-Item -Force $out "$out.1" }
  python bridge\telegram_bot.py *>> $out
  Start-Sleep -Seconds 10
}
