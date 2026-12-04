`tests/test_board.py`: `cos board` (`cos/bin/board.py`) from a stub admin `/query`,
the package's `ledger` and stub `gh`,
`rex-agents` and `rex` that log each call: the groups with each PR as its `PR` object's `last` (an earlier build's lifecycle-only read `not read yet`) and each worker from its Rex pane (working, idle, a waiting lead's prompt on one line, hung, error, gone),
a lead with no PR whose pane is hung,
idle or in error under leads stuck (`next: lead hung`, `lead idle`, `lead error`),
the inbox line,
the open asks for the human and the undelivered answers (not an earlier build's heartbeat item) under needs the human (count, oldest, `cos queue --next`),
with no open task too,
a done task's merge in the last 24h,
the oldest PR read on its first line,
then each open task whose PR was never read (an earlier build's lifecycle-only read counts as none, unless it found the PR merged or closed) or not in two polls (`<task> never read`, `<task> not read <age>`),
no mark from a session's `Owner` holding a wake on the same PR,
a PR with a live standing approval,
its repo on the merge list (`machine.json`'s `merge_repos`),
under quiet with `next: merging when verified: waits on <why>` from its `standing-waits:` note at its head,
one `SELECT`,
no `gh` call and no write;
`--all` (a section per ledger from one query, `no open tasks`, `no ledgers under`);
an unreachable admin API one line and exit 1 (with `--all`, each ledger's heading);
the open requests last (`board.requests_lines`: an owner line per owner,
then `req-<n> <status> <title>`,
a held one's followed by `when <terms>` and cut with its title,
done and dropped ones left out,
none when none is open,
every line within the width,
a title cut and its escape codes dropped,
never an ID),
cut to the terminal's width on the human's terminal and never through a pipe or for a chief (`COS_ROLE=chief`) on a terminal,
from the ledger alone: with Restate or Rex down they still print,
before the one line (with Rex down, under `rex-agents`' exit status and stderr) and exit 1,
and with Restate down no Rex call;
`--live` (one GraphQL call, Rex's panes, an ended task still from Restate, nothing written; with Restate down the board, one line and exit 1);
bad usage and no `LEDGER_DIR` refused.
