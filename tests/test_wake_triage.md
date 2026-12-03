`tests/test_wake_triage.py`: `scripts/wake_triage.py` on one hand-written Claude Code transcript in a temp config home, with no real data.
`rebuild` keeps only review wakes (a ci-failed-only wake is dropped) and counts a delivery shown twice once, its re-showing not ending its window.
It parses the WAKE header (repo, PR, sha7, flags, mixed) and its items: a Codex thread with its P2 badge, a corgea-security review body, a human thread, and corgea and corgea-security priorities.
It labels one wake of each kind: change (an Edit of the thread's path, a commit and a push, the thread changed), answer (`cos ack --ask`, its reason kept), and nothing (a human prompt and no tool use).
A peer prompt before any work does not end a window, and a push held past the human prompt that ends it still makes the wake a change.
A peer prompt after the session answered ends the window, so the pushed work it hands over is not the wake's.
A script a wake runs counts as the text it held then: a later rewrite that replies does not make the wake an answer.
The window's units weigh each call's tokens (input 1, cache write 1.25, cache read 0.1, output 5).
`score` prints the rule table, with the bot review body skipped by `low-risk-bot-summary` and no wrong skip.
