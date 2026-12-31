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
The `Report` fixture's tasks name no clone, so its `outcomes:` section reads `not scanned: no clone known` and still lists the PR another task's `repairs` names as escaped.
`Outcomes` runs on a real scratch clone of `acme/widgets` whose `origin/main` is ahead of its local `main`, with no config of the user's, and a ledger whose tasks merged long before the window: with `--since 1` the whole `outcomes:` section is compared with one literal.
Its commits give each scan rule its own input: an own commit by its squash subject and one by `Merge pull request #N `,
a revert of the own sha and one on a merge's second parent,
a mention,
and one mention refused by each rule (another repo's `owner/repo#N`, a longer `#N0`, a merge of a branch, the own commit of the task that repairs the PR, a commit dated before the merge).
Its notes give each store rule its own input: a classed note keyed by a sha makes its task escaped with the days after the merge,
a `[clean]` note with a candidate's sha moves it to none found,
one a character off leaves it to judge,
a `repairs` field makes the PR escaped with no note and takes its class from a note keyed by the fix task's name,
a classed note keyed by a PR URL marks the row of the task that built it and with no such task prints a row of its own with `-` (in a repo no task names too),
and a `[clean]` note keyed by a PR URL adds no row.
A task with no own commit on the branch is `not on main`.
A subject holding a line feed, an escape sequence and U+061C prints on one line, the line feed folded to a space as git's `%s` gives it and the other two escaped.
The run leaves the clone's files, `git status --porcelain` and refs as they were, and a `GIT_DIR` naming another repo changes no line.
A gone clone and an origin naming another repo (an ssh host alias) exit 0 with the reason in the header and the escapes the ledger knows; a clone whose objects are gone exits 1 with git's own error on stderr, as does a clone where no default branch resolves.
A folder named first that git cannot read is named on stderr (exit 1), and the next clone, whose origin matches, is scanned.
Outcome classes on two or more tasks join the lessons' class listing, and `[clean]` never does.
`Comparisons` files an intervention declaration with `ledger set` and compares its two recorded build IDs on the merged tasks in the report.
The same build on two repositories gives separate rows.
A launch after the first merge does not move that task to the other build or replace the settings printed for it.
An old task, a task active before its first tracked launch and an old todo task with a remembered worker count as untracked.
A fresh worker recorded while its launch is pending receives attribution after the launch completes.
A pending relaunch left at merge excludes a task that otherwise has an unambiguous build.
Two configurations before merge count as mixed, a dirty stamped build counts as unknown and a longer ID sharing a prefix counts as another build.
An attributed launch with unknown terms prints its build and unknown terms without a declaration.
Build, digest, model, effort and harness values containing a line feed, escape sequence and bidirectional format character print escaped.
One lesson class on the same task twice counts once, and a lesson recorded before the window counts if its task merged in the window.
A classed outcome keyed by another PR counts on the task that built that PR.
An unclassified repair counts as a known escape with incomplete coverage, and a clean note counts as no known escape.
With a scanned clone, undecided outcomes, unclassified repairs and a PR absent from the default branch count as incomplete, and a judged clean follow-up does not.
Human asks count only through the merge and only with `human` as the recipient.
The median weighted tokens line names how many tasks have transcript data and shows when no data is available.
A build with no merges says it has no comparison data, and a repo with only untracked tasks still shows exclusion counts.
A comparison without any merge in the window shows that it has no data.
A `clean` class, dirty build ID and identical pair of build IDs each name the invalid task and exit 1.
The improvement opportunities section groups merges by repo and takes the union of classed lessons and confirmed escapes with each affected task counted once.
The transcript and human ask counts are for affected tasks, while the incomplete outcome coverage is for the repo's merges in the window.
A lesson dated before the window counts when its task merged in the window, and a recent note on an older merge contributes nothing to opportunities.
Duplicate notes, the same class from both a lesson and an escape on one task, one affected task per repo and the reserved `clean` class do not inflate counts.
A PR-linked escape counts on the task that built the PR even when another task records it.
Classes sort by confirmed escapes first, then affected tasks, then name, and repositories sort by name.
Every intervention of the class shows the exact baseline and candidate build recurrence in that repo, with a missing build marked `no data`.
Untracked launches can count toward recurrence in the repo.
A repo needs at least two affected tasks of the same class to appear, and the section is absent when no repo qualifies.
`Proposals` records RSI proposal fields on scratch ledger tasks beyond the report's date window and checks every stage.
The report prints the current proposal, its plan and its reference fields.
A rejection needs a decision reference but can precede evaluation.
Method totals keep pending, inconclusive, retired and rejected proposals in the denominator, group retained with effective and distinguish retired from ineffective.
Missing plan fields, an invalid class, method or stage, and missing evaluation, human decision, intervention or result fields name the task and exit 1.
An observation linked to a different class or an invalid pair of builds fails without inflating the method totals.
Proposal fields on a request are absent from the task report.
The plan and references print escaped when they contain a newline, escape sequence and bidirectional format character.
The test checks that reporting proposals leaves the scratch ledger, state root and home unchanged, except for `HOME/Library` where macOS's system `python3` may cache startup modules.
