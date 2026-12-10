`tests/test_report.py`: `cos report` (`cos/bin/report.py`) run as the system `python3` runs it, on a scratch ledger read through the package's own `ledger`, scratch reviewer logs under the state root and a scratch lead transcript under a temp `HOME`, with event times set relative to now.
The whole report of the last 7 days compared with one literal.
The merged tasks: done with a `pr` inside the window,
in the order they merged,
and not a task done before the window though a later note,
a repeated `state=done` and a reopen closed again on its PR keep it updated,
a task done with no `pr` or on a change key that is no PR,
or a task done in the window,
reopened and dropped,
while a task merged before the window,
reopened and merged again inside it on another PR counts.
Reviewer asks per merged task: the median (of an odd count, and of an even count in the 30-day window, the mean of the middle two),
the max and the three highest,
each task with its own count,
from the `reviewer` and `reviewer-<x>` logs,
an ask relayed as `<task> via <machine>` counted for its task,
while a `lesson` line,
a line with no `from`,
an ask from a task that did not merge,
and the `design-advisor` and `reviewers` logs count for nothing,
a second name for a reviewer log (a symlink) counts it once,
and a file beside the logs is no log.
Tokens from a lead transcript and its subagent's, with each message id counted once, by its record with the most output tokens, and each kind of token weighted, and the merged tasks with no transcript listed as not in reach.
Lessons recorded in the window (not one recorded before it),
the ones with no class counted (a bracket inside a lesson, or a Markdown link at its start, makes no class, while a class alone, at the end of its lesson, is one),
a class on two tasks printed with its lessons,
and a class on one task left out even when that task records it twice,
as is a `decision:` note.
Findings recorded in the window (not one recorded before it) counted as left open (`open_risk:`) and sent back (`send-back:`),
each of the six origins printed with its two counts in the order of `ORIGINS`,
each with a finding,
a window with no finding printing all six at zero,
and a finding with no origin or an unknown one (`[typo]`, `[later]`) counted apart and in the totals,
two left open and one sent back.
A task whose `repairs` names, in another case, the PR another task built prints `built by` that task, then that task's `open_risk` notes oldest first, the one recorded before the window included, while its `send-back:` note and another task's `open_risk` notes are left out;
one set before the window whose repaired PR no task on the ledger built prints `built by no task on this ledger`;
and one whose `repairs` is a compare key another task's `pr` holds prints `no PR URL`.
Two runs on the same inputs print the same output.
A run,
launched as `python3 cos/bin/report.py` with no `-B`,
leaves every file and folder under the state root and `HOME` as it was,
bytes and mtimes included,
but `HOME/Library`,
where macOS's `python3` caches its own startup modules,
the ledger child run with no `-B` and its bytecode cache sent under the state root,
so a write of its own would show.
A title, a lesson and an `open_risk` note holding a newline, an escape sequence and U+061C, a bidirectional format character, print on one line, quoted and escaped, with no raw control or format character in stdout.
`--since 30` widens the window to take the task merged 10 days ago.
Failures exit 1 with the cause on stderr: a `LEDGER_DIR` with no `events.jsonl`,
a ledger `ledger` refuses as malformed,
a reviewer log line that is no JSON object (named with `1 lines skipped`, while the rest of the report prints in full),
and an unreadable reviewer log (named with its `PermissionError`, while the other log's asks still count under a label saying one log was unread),
no readable reviewer log (no counts printed),
and a done task whose history `ledger show` cannot give (a name of digits alone, read as an inbox item that does not exist, or as one that does),
named on the merged line as one whose merge time is unknown,
as is a done task whose PR was set only today,
after a done before the window,
while one whose done and PR both came before the window is left out quietly,
though a note and a repeated `state=done` and `pr=` today keep it updated.
A merge dates by the move into done made while the current PR was set, a `pr=` that cleared it counted.
A file where the `subagents/` folder would be means no subagents, and the lead transcript's tokens still count.
An unlistable `subagents/` folder, or one under an unreadable parent, is named with its cause, exit 1, and its task's tokens are left out as not in reach; a state root holding a newline and an escape sequence, with no reviewer log, prints escaped.
Usage errors (`--since 0`, `--since x`, `--since` alone, an extra argument after `--since 7`, a bare argument) exit 2 with the usage line and print nothing on stdout.
