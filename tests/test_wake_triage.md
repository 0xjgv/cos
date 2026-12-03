`tests/test_wake_triage.py`: `scripts/wake_triage.py` on hand-written Claude Code transcripts in temp config homes, with no real data.
`rebuild` keeps only review wakes (a ci-failed-only wake is dropped) and counts a delivery shown twice once, its re-showing not ending its window.
It parses the WAKE header (repo, PR, sha7, flags, mixed) and its items: a Codex thread with its P2 badge, a corgea-security review body, a human thread, and corgea and corgea-security priorities.
It labels one wake of each kind: change (an Edit of the thread's path, a commit and a push, the thread changed), answer (`cos ack --ask`, its reason kept), and nothing (a human prompt and no tool use).
A peer prompt before any work does not end a window, and a push held past the human prompt that ends it still makes the wake a change.
A peer prompt after the session answered ends the window, so the pushed work it hands over is not the wake's.
A script a wake runs counts as the text it held then: a later rewrite that replies does not make the wake an answer.
The window's units weigh each call's tokens (input 1, cache write 1.25, cache read 0.1, output 5).
`score` prints the rule table, with the bot review body skipped by `low-risk-bot-summary` and no wrong skip.
A reply or resolve counts only when a command or a script it runs sends it.
Reads and mentions leave a wake `nothing` with no fixed ids: an `rg` for the calls, a GET of a thread's replies with or without `-X GET`, a `cd` into `.cos/replies`, an `unresolveReviewThread` mutation, a Python script that names the calls, and a `ledger say`.
A Python script's GraphQL resolve, a shell function's GraphQL reply, a script a heredoc makes and runs in one command (after a record stamped a millisecond later), and a `sed` copy of that script each count.
`done_at` is the held push's time for a change, the reply's for an answer, and null for nothing.
A redelivery that arrived before the earlier delivery's held push is skipped by neither `redelivered-key-answered` nor `items-seen-answered`; one that arrived after it is skipped by both.
A first delivery to a second session is no redelivery, while `items-seen-answered` still skips it on the first session's earlier answer.
