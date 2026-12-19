`tests/cos-start-refuse.sh` (it sources `tests/cos-start.bash`,
the stubs and helpers each `tests/cos-start-*.sh` shares,
which drops an inherited `*/cos/shims` from PATH so it runs from a lead's shell,
and gives `spec`,
a fixture brief in the shape `cos start` reads,
its `## Scope` ending in a `files:` line): `cos start`'s refusals before any change.
A bad lead name,
the name `driver` (the chief's ledger name),
a task filed by `ledger request`,
a ledger that cannot be read,
a missing brief,
a brief out of the spec's shape (`cos/bin/spec.py`),
under `--dry-run` too,
with a line per problem and the template of at most 12 lines,
changing no state: no `## Goal`,
`## Done criteria`,
`## Open choices` or `## Scope` heading,
two of them at once (a line each),
a `## Done when` heading in place of `## Done criteria` (named in the refusal),
an empty Goal or Scope,
no done item,
a done item without `proof:` text or with blanks alone after it,
a done item with nothing before its `proof:`,
an open choice without `default:` text or with blanks alone after it,
an open choice with nothing before its `default:` and `decides:`,
an open choice without a `decides:` of exactly one of lead,
chief or human (the template's `lead|chief|human` and `lead/human` included),
`(none)` beside a choice,
a Scope with no `files:` line (none, one listing no path or only a comma and empty backticks, one indented, one spelled `Files:`, one inside a fenced block),
a `files:` path that is absolute,
climbs out with `..`,
or is the repo itself (`.` or a backticked `./`),
a `files:` word that is a glob or placeholder (`*`, `?`, `<path>`),
a `repairs:` line naming an issue,
a compare key,
PR 0,
a URL with more after it or nothing,
a second `repairs:` line,
and a `review:` line with no reason or one that does not print,
in a fenced block,
in another section or after a nested fence that ends `## Scope` early,
a bad value shown escaped,
a line each,
a branch named for a wt-impl subcommand,
a terms file beside the brief without the lead terms,
a folder outside a git repo,
a missing `--done` (with the usage, which `--help`, `-h` and no arguments print),
no `LEDGER_DIR`,
and `--profile`,
with a name or none and under `--recover` too (naming the change: every lead is the poteto lead, and lean work goes to the harness's native subagents),
and a task that names another lead,
under `--recover` too (naming `ledger set <task> lead=` to clear it),
each refuse.
A brief in the shape passes a `--dry-run` start,
with a heading inside a fenced block that is no section,
numbered done items,
a `proof:` on an indented continuation line,
a `proof:` and a `default:` of `[]`,
a fenced block after a done item whose list lines are no items,
a `proof:` whose text is a fenced block,
open choices with a default and a decider,
one followed by a full stop,
and a `files:` line of backticked,
`./`-led and `/`-ended paths split by commas and blanks,
continued on lines indented by a tab or spaces up to an unindented line,
with one path twice,
one that exists nowhere and a route named in brackets (`app/[id]/page.tsx`),
after a fenced block whose `files:` line is no list;
such a brief records `done_items=5` and,
with no `repairs:` or `review:` line,
neither field,
and one whose `repairs:` line outside a fenced block,
after one inside it,
names a backticked PR URL records it as `repairs=`,
an indented `review:` line inside that block being none and one after it recorded as `needs_review=`.
`COS_QUEUE_MAX` PRs waiting on the human in `cos queue`,
read from the state root's `wakes.db`,
refuse the start,
under `--dry-run` too,
ending with the promise to file,
`ledger request --promise --when 'queue<N' -- 'held: <the rerun line>'`,
one shell line whose text is the rerun line even when an argument holds a single quote;
a bad cap refuses, and a start under the cap runs.
`COS_LEADS_MAX` (5 by default) open tasks with a lead in the ledger,
as a stub board's `leads` counts them,
with the queue empty and the load 0 so only this cap can hold,
refuse the start,
under `--dry-run` too,
naming the count,
the cap and each open lead,
ending with the promise on `leads<N`,
and with no write the ledger,
`wt-impl` or `rex-agents` stub sees;
4 open leads let it run, a cap set refuses at that many and stays on the rerun line (after `COS_QUEUE_MAX` and before `COS_LOAD_MAX` when all three are set), and a cap of 0, `05`, `-1` or `x` refuses.
A rerun whose own todo task is among the 5 is not held, and beside 5 others it is held on `leads<6`, so one ending lifts the hold and the promise together.
A board that fails warns `ledger board exited <rc>` under ledger's own error line, and one that prints no `leads` warns `ledger board printed no leads count`; either says the cap is not checked and lets the start run.
On a real ledger (`cos/ledger`, 5 open leads and a request) the board refuses the start on `leads<5`, `promises.judge` reads that term on the same board as not holding, and with one lead done both pass.
A 1-minute load at or over `COS_LOAD_MAX` (3 by default, 2.5 set) a core,
read from a stub `os.getloadavg` and `os.cpu_count` (4 cores) that `tests/cos-start.bash` loads as `sitecustomize`,
refuses the start with the load,
the cap and the promise on `load<N`,
N the cap times the cores exactly (the same N the hold compares),
a term `when.py` accepts,
and changes no state;
each cap set for the start stays on the rerun line, the queue hold's included;
`--dry-run` is not held, a cap of 0, with over 4 decimals or not a number refuses, and a load just under the cap gets past it.
An open task in another ledger of the repo that holds the branch refuses the start, named with its ledger, as does the same holder when the start names the repo by a folder in it, and when wt-impl resolves the name to a branch an open task holds (refused before the task's fields are recorded).
A ledger whose board cannot be read refuses, and a check that crashes names no holder.
A done task, another repo's task, another branch and the task itself on rerun leave the start free.
An open task of the repo on the ledger that shares a path with the brief's `files:` refuses the start before any change,
under `--dry-run` too,
with a line per task naming the shared paths and their sources (a stub board: a task whose brief declares `README.md`, and one whose worktree holds an untracked `src/x.py` under the brief's `src/`),
then the `other:` line of a worktree on a branch no task names,
then how to answer;
another repo's task, a done task and one whose brief shares nothing print nothing.
`--after` on one task still refuses naming the other;
a name no task has, a task that shares nothing and a done task under either flag each refuse with every line, as do one task under both flags, a second `--after`, a flag value that is no task name of the ledger's grammar (one with `_` is), and either flag with `--recover`.
Answered (`--after` one and `--beside` the other, or `--beside` both), a dry run passes, prints every line under a note naming each answer on stderr, and its fields step records `after=<task>` and `beside=<task>,<task>`.
A rerun reads the `after=` and `beside=` the board shows on the lead's task, lets the newest answer win (`--after` takes its task out of `beside=`, `--beside` clears an `after=` of its task) and records only the fields that change, none with no flag;
a task whose own `after=` names the lead, and one whose `beside=` lists it, still refuse until `--beside` names them.
An `after=` that comes back to the lead refuses naming the circle and each way out,
with every line: `--after` a task whose own `after=` names the lead,
`--after` a task whose `after=` names a task that shares nothing and whose `after=` names the lead,
and that chain from the lead's stored `after=`,
each offering `--beside` for the lead's `after=` task and `ledger set <task> after=` for each other task on it;
a stored `after=` of a task that shares nothing on a circle offers no `--beside`, only `ledger set o after=` and `ledger set <task> after=` for the rest;
a loop of `after=` fields that never reaches the lead, and a chain through a done task, do not.
A stored `beside=` holding a newline gives only its task names, so the fields step records one `beside=`, and a stored `beside=` of prose answers nothing.
A start on the other line's own branch prints no `other:` line, a live worker of the lead's owned by this conversation starts nothing and refuses nothing, and a real start records the answers with the task's fields.
Given `--after` and `--beside`, that live worker's start says on stderr they went unrecorded and how to record the whole assignment with `ledger set`.
A task whose worktree of the repo git cannot read refuses, naming the task and the folder, and records nothing; a ledger whose board cannot be read refuses.
A worktree no task names that git cannot read prints a warning naming it and lets the start run.
An open task whose repo is a folder outside git leaves the start free with a warning naming the task and the folder;
an open task whose repo is missing or names no folder,
a done task of that folder on a worktree's branch,
and a worktree on a branch with no history in common with `main` that holds a file (made as `git worktree add --orphan` would, which git before 2.42 lacks) each leave it free with nothing on stderr.
