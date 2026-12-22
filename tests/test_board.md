`tests/test_board.py`: `cos board` (`cos/bin/board.py`) from the PR docs the test writes to `<state root>/wakes.db` (`wakes.write`),
the package's `ledger` and stub `gh`,
`rex-agents` and `rex` that log each call: the groups with each PR as its PR doc's `last` (an earlier build's lifecycle-only read `not read yet`) and each worker from its Rex pane (working, idle, a waiting lead's prompt on one line, hung, error, gone),
a task with no lead (the chief's own) as `worker=chief`,
never `gone` or `next: resume` (no PR: `next: chief working` under quiet; a PR: its PR's next),
a lead with no PR whose pane is hung,
idle or in error under leads stuck (`next: lead hung`, `lead idle`, `lead error`),
a lead with a hung pane in a `cos teammate ask` (held by the test, behind another ledger's) under leads working as `worker=working, waiting on reviewer since <HH:MM>Z (queue 1)`,
and as the wait alone when Rex reads nothing of its pane,
a wait shown on the task its lead runs (task `login`, led by `ana`, whose ask it is) and not on the task named like that lead (task `ana`, led by `bea`, still `lead hung`),
the inbox line,
the open asks for the human and the undelivered answers (not an earlier build's heartbeat item) under needs the human (count, oldest, `cos queue --next`),
with no open task too,
a done task's merge in the last 24h under `merged or closed in the last 24h:`,
the oldest PR read on its first line,
then each open task whose PR was never read (an earlier build's lifecycle-only read counts as none, unless it found the PR merged or closed) or not in two polls (`<task> never read`, `<task> not read <age>`),
no mark from a session's wake the same PR's doc holds (`sessions`),
no `gh` call and no write (`wakes.db` keeps its bytes; an empty `wakes.db-wal` and its `wakes.db-shm`, which macOS's SQLite keeps after a read, do not count),
from a conversation's shell too (no `board-cursor` folder);
`after=` and `beside=` an earlier cos stored on a task changing nothing it prints;
with no `wakes.db` yet, as before the loop's first pass, each open task's PR never read and no `wakes.db` made;
`--all` (a section per ledger, `no open tasks`, `no ledgers under`);
a `wakes.db` that is not SQLite one line (`cos board: <path>/wakes.db: file is not a database`) and exit 1 (with `--all`, each ledger's heading);
the open requests last (`board.requests_lines`: an owner line per owner,
then `req-<n> <status> <title>`,
a held one's followed by `when <terms>` and cut with its title,
done and dropped ones left out,
none when none is open,
every line within the width,
a title cut and its escape codes dropped,
never an ID),
cut to the terminal's width on the human's terminal and never through a pipe or for a chief (`COS_ROLE=chief`) on a terminal,
from the ledger alone: with `wakes.db` unreadable or Rex down they still print,
before the one line (with Rex down, under `rex-agents`' exit status and stderr) and exit 1,
and with `wakes.db` unreadable no Rex call;
`--live` (one GraphQL call, Rex's panes, an ended task still from `wakes.db`, nothing written; with `--delta` a second read with nothing changed only its header lines, needs the human and the count; with `wakes.db` unreadable the board, one line and exit 1);
`--live` deriving each PR from its doc's `last` and `no_checks` wait, as `cos serve`'s loop does (`wakes.observed`) (a PR an hour into its wait at its head, last read closed at another head, open at that head again: `human merges`);
`--live` counting the accounts a `bots` rule names as review bots (four rounds of one: `next: 4 bot review rounds, lead not woken`), on the PR the rule is for alone;
`--live` keeping a PR's merged `last` over an open read of it, as `wakes.observe` does (`next: close`), an earlier build's lifecycle-only merged `last` too (`(merged)`, for a gone lead `next: close`, not `resume`), and showing a PR open again after a closed `last`;
`--delta` from a conversation's shell (`CLAUDE_CODE_SESSION_ID`): its first read the whole board, as plain `cos board` prints it;
a read with nothing changed the header lines, needs the human in full and `<n> tasks and <m> requests unchanged since <HH:MM>Z`, the time its cursor (`<ledger>/board-cursor/<hash>.json`) recorded;
a task whose PR changed and a new request, each under its group or owner heading;
a branch (`cache/10m` to `cache/20m`) and a request title (`30d` to `7d`) that changed only in a number and unit, since a row compares as printed;
a no-PR task and a request that closed named once on `no longer open: <task>, <request>`, a task whose PR merged not named there, nor when its merge leaves the 24h window;
a task whose PR merged once under `merged or closed in the last 24h:`, then counted;
another conversation's first read the whole board, leaving the first conversation's cursor as it was;
with Rex down the requests and the count, exit 1, and no task named as no longer open, so the next read prints every open task's row again and names a task that ended meanwhile;
`--all` a cursor and a count per ledger;
no conversation id, or two harnesses' ids, the whole board, one stderr line and no cursor;
a cursor it cannot write (`board-cursor` a file, or a folder where the cursor goes) the whole board, one stderr line, exit 0 and no temp file left;
a read into a pipe whose reader is gone no cursor;
a cursor whose time it cannot print (`1e308`), or whose lines are not text keyed by text, the whole board, then a cursor the next read uses;
bad usage refused with no `wakes.db` made;
without `LEDGER_DIR`, plain and `--live` read the one ledger whose `chief.json` cwd is this folder's repo, from a subfolder spelled through a symlink and `LEDGER_DIR`, when set, still decides;
outside any chief's repo,
in a repo whose git directory sits beside its chief's repo's,
in a repo with two ledgers,
and for `--delta` (which writes its cursor),
from a conversation or not,
exit 2 with one line giving the cause and naming the ledgers under the state root and `--all`,
no cursor and no `wakes.db`.
