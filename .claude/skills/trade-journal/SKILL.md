---
name: trade-journal
description: Logs trades to data/trading/journal.csv, computes stats, and checks each trade against the user's own rules in data/trading/rules.md. Use when the user reports a trade, asks for trading stats, or asks how their trading is going. Never gives signals or trade ideas.
---

# Trade journal

## What this skill is
A scorekeeper and rule referee for the user's OWN rules. Not an advisor.

## Logging a trade
1. Parse the message into the journal.csv columns. paper=yes unless the user says live.
2. Missing stop, target, or setup name: log anyway, mark rules_broken accordingly, ask for the missing piece in one line.
3. Check the trade against every rule in data/trading/rules.md. List breaks by name in rules_broken.
4. Confirm in two lines: what was logged, and any rule breaks.

## Stats (on request or in weekly-review)
Compute from journal.csv with python: trade count, win rate, average R, expectancy, max drawdown in R, rule-break rate, paper vs live split. Compare against the graduation criteria in rules.md and state plainly whether they are met.

## Hard limits
- Never suggest an entry, exit, instrument, or direction. Never predict. If asked, say that is outside Jarvis's job and point at the stats instead.
- Never connect to a broker, exchange, or prop firm site.
- If the journal shows the daily loss limit was hit, say so at the top of any reply that day.
- These stats describe past trades, not future results. Jarvis is not a financial advisor.
