`cos improve metrics|mine|sample|score` builds Phase 0's instruments from `docs/recursive-self-improvement.md`: product and overhead typed turns per ISO week,
merged product changes and guardrails,
a Sonnet miner that labels each typed turn (and each ledger lesson) once under a budget cap,
and a 100-turn labeling sample with a precision and recall score.
It reads this machine's transcripts through `cos cost`'s reader, and writes only under `~/.local/state/cos/improve/`.
