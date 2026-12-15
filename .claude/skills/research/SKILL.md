---
name: research
description: Researches any question with current sources and returns a one-page answer with citations. Use for "look into", "research", "compare", "is X worth it", or any question needing facts newer than training.
argument-hint: [question]
---

# Research: $ARGUMENTS

## Steps
1. Decide the 2 to 4 sub-questions that actually answer it.
2. WebSearch each. Prefer primary sources (official docs, vendor pages, .gov, .edu) over blog posts. Fetch the best pages.
3. Answer in chat (Telegram length) if it fits in 15 lines. Otherwise write data/notes/research-<slug>-YYYY-MM-DD.md, one page: Answer first, then evidence bullets, then Sources as [Title](url).
4. If sources disagree, show both sides in one line each. If the answer is genuinely unclear, say so.

## Rules
- Anything about prices, deadlines, versions, or who-holds-a-role is looked up, never from memory.
- Mark paywalled or unverifiable claims as such.
- No purchase or financial recommendations as "do this", give the tradeoff and let the user decide.
