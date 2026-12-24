`tests/cos-start-recover.sh` (it sources `tests/cos-start.bash`, then makes the accounts and Codex plugin the other `tests/cos-start-*.sh` make): `cos start --recover`.
The recovered task's brief is out of the spec's shape (`cos/bin/spec.py` refuses it), and `--recover` relaunches it all the same.
`--recover` refuses a dropped task, a live worker (naming the `husk:` steps), a task whose PR merged (`--dry-run` too) or cannot be read (`--dry-run` still prints the unknown state with `change.py read`'s reason), or whose PR ended between the first read and the relaunch;
a line `change.py` writes to stderr beside a state it read leaves that state as read (`OPEN`);
the test's `python3` wrapper adds that line, and runs the python3 after its own directory (`cos/shims/next-path.sh`), so a shim on PATH that searches PATH again never finds the wrapper;
with a relative `TMPDIR`, the read's stderr file is the caller's, and none is left in the lead's worktree or the caller's directory;
and, for a lead with a rex-agents record, one that exited cleanly or runs elsewhere on Reason, checked after the refresh.
It resumes as the task's owner, placed by a launch's flags (`--new-session <ledger>-leads` with no playground yet; `tests/test_leadpane.py` has `--with` a lead in a tab with room), and writes no rex-agents record or new launch attribution.
A recover brief holds the task's brief, done, head, PR state, unpushed commits, uncommitted files, lessons and decisions, never the old terms;
the terms go in a new terms file, and a foreign one there refuses;
a failed launch says so on the task and matches `--dry-run`, and a rerun recovers from that brief, records it, sets `lead=<lead>` on a task that names none, sets no state and makes no worktree;
a second recovery nests none of the first.
A failed relaunch keeps the earlier attribution and leaves the replacement pair pending.
A successful relaunch clears the pending pair and records its package build and replacement terms digest together.
No other task's lesson (this ledger, a sibling one, distill's outcomes) is in a recovered lead's brief or terms.
Once the test repo has an origin, the terms' repo memory is its `<owner>-<repo>` folder.
`--recover` keeps the task's code mode (its terms after the lead's), harness and account, turns the task's `requires=` skills on in its settings, and records no `profile`;
a task recorded under any profile (`humanlayer`, `tester`, `poteto`, `poteto-auto`, `lead`) recovers as the poteto lead, its dry run the same as a task's with none, and a real recover of a `humanlayer` task launches with the lead's harness, `bypassPermissions`, settings and terms;
and refuses `--code-mode`, `--requires`, `--check`, `--harness` and `--why`, with `--account` or without.
`cos terms --hook` renders the same terms for a recovered lead in Code Mode.
`COS_LEADS_MAX` holds no `--recover`: not with the ledger's open leads at the cap counting the task's own, nor with 5 others beside it.
It relaunches on the recorded model ID and effort over the harness's alias, a task with none recorded (one started before cos recorded them) relaunching on its harness, and records them again.
It relaunches on the task's `account` whatever `COS_LEAD_CONFIG` its caller has (`default` with no `CLAUDE_CONFIG_DIR` in its flags or rex-agents' environment), and on the caller's for a task with none.
`--account <name>|default` naming another folder than the task's moves the lead: it relaunches on that account,
saying why,
with no `rex-agents resume` though the conversation is resumable,
a clean exit no refusal,
and records `account=` after the launch,
so a failed launch keeps the old account and a rerun moves it;
`--dry-run` prints that launch and changes neither the task nor the ledger.
The task's own account, by its name or through a link to its folder, is a plain `--recover`: it resumes, and a clean exit refuses it.
With no pstack on the account the profile fails: the task's own account still resumes, and a move to it stops before any launch.
An unknown account (naming the accounts that exist, before rex-agents is read), a Codex lead, every other flag (each alone with its operand) and a live worker (naming `rex-agents cleanup --name r` once the account is known) are refused before any change.
A conversation the worker's record holds (under the task's owner, else the caller) is refreshed and resumed.
A task last launched on `gpt-6.2-sol` relaunches on Codex with the lead's terms on Codex, `cos terms` named with `--harness codex:gpt-6.2-sol:high`;
a `poteto-sol` task that recorded no harness, model or effort relaunches on the default harness (`claude:opus:low`, with no `leads.json`), since its profile field names nothing.
`--recover` reruns `wt-impl <branch>` from the root first: a stale include copy refreshed, a newer copy, a tracked file and an uncommitted edit kept, the line in `--dry-run`, a failed run one warning.
A retired recorded model stops `--recover` before the `wt-impl` refresh and any resume, a resumable conversation's included, with one `ledger ask <task> ... --to human --key model-unavailable:<task>:<model>` (none under `--dry-run`), exit 1.
Once the task records another model (the human's pick), a resumable conversation whose rex-agents record runs another model or effort is relaunched on the task's, saying why, with no `rex-agents resume`; one whose record matches the task resumes.
A record whose Claude Code conversation has no transcript in any config home (its lead killed before its first turn) is relaunched, saying why, with no `rex-agents resume`, and one whose transcript is only under the task's `account` resumes.
In a Cargo worktree, a `target/` link elsewhere, or one the branch tracks, stays; one that still links the root's, `--recover` replaces: `--dry-run` prints the step and leaves the link, and a real recover gives the lead a `target/` directory of its own.
