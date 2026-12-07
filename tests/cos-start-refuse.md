`tests/cos-start-refuse.sh` (it sources `tests/cos-start.bash`,
the stubs and helpers each `tests/cos-start-*.sh` shares,
which drops an inherited `*/cos/shims` from PATH so it runs from a lead's shell,
and gives `spec`,
a fixture brief in the shape `cos start` reads,
its `## Scope` ending in a `files:` line): `cos start`'s refusals before any change.
A bad lead name,
the name `driver` (the chief's ledger name, the one actor whose review waiver counts),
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
a Scope with no `files:` line (none, one listing no path or only a comma and empty backticks, one indented, one spelled `Files:`),
a `files:` path that is absolute,
climbs out with `..`,
or is the repo itself (`.` or a backticked `./`),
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
with one path twice and one that exists nowhere.
`COS_QUEUE_MAX` PRs waiting on the human in `cos queue`,
read from a stub admin `/query`,
refuse the start,
under `--dry-run` too,
ending with the promise to file,
`ledger request --promise --when 'queue<N' -- 'held: <the rerun line>'`,
one shell line whose text is the rerun line even when an argument holds a single quote;
a bad cap refuses, and a start under the cap runs.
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
then the `other:` line of a worktree on an unmerged branch no task names,
then how to answer;
another repo's task, a done task and one whose brief shares nothing print nothing.
`--after` on one task still refuses naming the other, and a name that overlaps nothing, one task under both flags, a second `--after`, and either flag with `--recover` each refuse.
Answered (`--after` one and `--beside` the other, or `--beside` both), a dry run passes, prints the `other:` line as a note on stderr, and its fields step records `after=<task>` and `beside=<task>,<task>`;
a rerun keeps the `after=` or `beside=` the board shows on the lead's task and adds to it, a start on the other line's own branch prints no note, and a real start records the answers with the task's fields.
A ledger whose board cannot be read refuses.
