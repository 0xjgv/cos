`tests/cos-start-recover.sh` (it sources `tests/cos-start.bash`, then makes the accounts, user profiles and Codex plugin the other `tests/cos-start-*.sh` make): `cos start --recover`.
`--recover` refuses a dropped task, a live worker, a task whose PR merged (`--dry-run` too) or cannot be read (`--dry-run` still prints the unknown state), or whose PR ended between the first read and the relaunch;
and, for a lead with a rex-agents record, one that exited cleanly or runs elsewhere on Reason, checked after the refresh.
It resumes as the task's owner, placed by a launch's flags (`--new-session <ledger>-leads` with no playground yet; `tests/test_leadpane.py` has `--with` a lead in a tab with room), and writes no rex-agents record.
A recover brief holds the task's brief, done, head, PR state, unpushed commits, uncommitted files, lessons and decisions, never the old terms;
the terms go in a new terms file, and a foreign one there refuses;
a failed launch says so on the task and matches `--dry-run`, and a rerun recovers from that brief, records it, sets no state and makes no worktree;
a second recovery nests none of the first.
No other task's lesson (this ledger, a sibling one, distill's outcomes) is in a recovered lead's brief or terms.
Once the test repo has an origin, the terms' repo memory is its `<owner>-<repo>` folder.
`--recover` keeps the task's code mode,
profile (a task with none, or `poteto`, recovers as `lead` and records `profile=lead`, the code-mode terms after the profile's),
harness,
account and permission mode,
and refuses `--code-mode`,
`--requires`,
`--check`,
`--profile`,
`--harness`,
`--why` and `--account`.
`cos terms --hook` renders the same terms for a recovered lead in Code Mode.
It relaunches on the recorded model ID and effort over the harness's alias, a task with none recorded (one started before cos recorded them) relaunching on its harness, and records them again.
It relaunches on the task's `account` whatever `COS_LEAD_CONFIG` its caller has (`default` with no `CLAUDE_CONFIG_DIR` in its flags or rex-agents' environment), and on the caller's for a task with none.
An unknown permission mode refuses before the worktree refresh, while a conversation the worker's record holds (under the task's owner, else the caller) is still refreshed and resumed with an unknown mode or a deleted profile.
A `poteto` task last launched on `gpt-6.2-sol`, or a `poteto-sol` task that recorded no harness, model or effort, relaunches on Codex with the lead's terms on Codex, `cos terms` named with `--profile lead --harness codex:gpt-6.2-sol:high`.
`--recover` reruns `wt-impl <branch>` from the root first: a stale include copy refreshed, a newer copy, a tracked file and an uncommitted edit kept, the line in `--dry-run`, a failed run one warning.
A retired recorded model stops `--recover` before the `wt-impl` refresh and any resume, a resumable conversation's and a deleted profile's included, with one `ledger ask <task> ... --to human --key model-unavailable:<task>:<model>` (none under `--dry-run`), exit 1.
Once the task records another model (the human's pick), a resumable conversation whose rex-agents record runs another model or effort is relaunched on the task's, saying why, with no `rex-agents resume`;
one whose record matches the task resumes, and an unknown permission mode refuses before the refresh when the record runs another model, since a relaunch needs the profile.
A record whose Claude Code conversation has no transcript in any config home (its lead killed before its first turn) is relaunched, saying why, with no `rex-agents resume`, and one whose transcript is only under the task's `account` resumes.
