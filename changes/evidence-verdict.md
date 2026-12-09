`cos evidence` runs in Python now,
as `verify.judge` in `cos/bin/verify.py`,
with the same lines and exit codes,
but that it escapes each character left in its output that a terminal cannot show,
accepts a regular evidence file of at most 1 MiB,
and fails on a `git log` failure unless each of git's messages names an absent commit or repo.
`cos queue` stalls a ready PR of a task with a `check` or a brief on that one verdict,
`not verified at <sha7>: <first problem>`,
in place of its own `not verified` and `rules not checked` reasons,
and as `its task changed while it was read` when,
between its two reads,
the task's stored `pr` changed,
the task ended,
or its fields changed while either read gives it a `check` or brief.
A later head keeps an earlier head's review while the PR's own diff has the same patch id (`git patch-id --verbatim`, from the one merge-base of the PR's base commit and each head).
So a base merge that changes a line within 3 lines of a PR hunk now voids the review, where `covers.py` kept it: the lead asks for one review of the fix delta.
`cos verify` no longer audits units or counts skipped tests, and `cos queue` no longer shows `removed in diff` or `tests skipped`; a record an older cos wrote still reads.
Gone: `cos/bin/covers.py`, `briefcheck.py`'s command line, `change.py key`, `cos audit --agent-after` and `verify.py --judge`.
