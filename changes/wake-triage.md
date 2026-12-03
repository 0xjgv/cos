`scripts/wake_triage.py` labels each review WAKE (review threads, PR comments or CHANGES_REQUESTED) from the woken session's own Claude Code transcript as change, answer or nothing.
`rebuild` writes one row per wake to `.cos/wake-triage/wakes.jsonl`: its items with author class and priority, its window's units, and what the session did.
`score` prints base rates per item class and scores cheap skip rules on wakes they were not designed on: wakes skipped, wrong skips, units saved per week, and what delaying a skipped wake to a later one would save.
It reads transcripts only and is not part of the installed package.
