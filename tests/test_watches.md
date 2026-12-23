`tests/test_watches.py`: `cos watches` (`cos/bin/watches.py`): one row per PR from a ledger task and a subscriber in a `PR` or `Branch` doc of the test's own `wakes.db` (seeded under its scratch state root,
each PR's state its `PR` doc's `last` and none before a read: its session's liveness and a gone owner flagged,
a declined one not,
the owner and a pending wake kept,
each subscriber's last wake on that PR from the doc's `sessions` (none for a session the doc keeps nothing for),
a PR whose doc holds `ended` skipped,
the loop's own `Loop` row skipped,
a Branch row following its newest push past a merged PR on a reused branch,
a lead's Branch row landing on its task's PR row,
no timeline link,
an unreadable `wakes.db` (bytes that are not SQLite) leaving the rows and the PR states out with `unread: <path>: file is not a database`,
exit 1);
each watcher's session live (a lead's pane, its address from Reason), gone or unknown (a failed `reason-network who` or `rex-agents status --all`, exit 1 and no crash);
a PR row flagged for a woken owner gone or unknown,
and for bot review rounds its lead is not woken for,
the ledger task row of a task with no lead (the chief's own) reading `chief` with no conversation,
not even a former lead's that rex-agents still records under its id,
not woken and never flagged gone,
and `never read` or `not read <age>` when a ledger task or a subscriber that has not declined follows it (a branch's offline subscriber, not woken, included) and its `PR` doc's last read is missing or two polls (`COS_POLL_S`, 330 s) old,
a PR whose one subscriber declined,
a pushed branch with no PR (its subscriber gone) and a ledger task's PR an earlier build's lifecycle-only read found merged (its lead gone) not flagged;
nothing read from a `.sessions/pr-state.json` or `.sessions/wakes.jsonl` left on disk;
the last WAKE and its outcome, torn `wakes.jsonl` lines skipped;
open alerts on their PR;
events newest first;
no `gh` call or Reason write;
`--serve` refusing a request with no or a wrong token or a foreign Host and any POST.
Stubbed rex-agents and reason-network, temp state roots.
