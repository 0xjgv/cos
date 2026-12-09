`tests/cos-check.sh`: `cos check` runs the task's `check` from its worktree root and writes `.cos/check/<sha>.log`: the header (`sha`, `tree`, `command`, `host`, `started`), the command's stdout and stderr, then `# exit: <n> wall_seconds: <s>`, and prints the exit and the log path.
It names `$LEDGER_AS`'s task when given none, and adds `.cos/` to the repo's `info/exclude`, so its log leaves the worktree clean.
It exits with the check's exit (3 for `exit 3`, 1 for a failing pipeline, 143 for a check killed by a signal), each written to the footer.
The check reads no input: its stdin is `/dev/null`.
A check that edits a tracked file or moves `HEAD` keeps its log, footed `# exit: 1`, says why and exits 1.
So does a check that leaves the index unreadable: the log and stderr name `git status`'s failure with git's own last line.
`cos check` killed mid-run leaves no log at the SHA and no temp file.
A `.cos/check` that is a file refuses with `cannot create`, after the `OSError` that caused it.
A worktree whose `git status` fails (a corrupt index) is refused before the check runs, with git's line and then `git status failed in <worktree>, so the check did not run`, and no log.
It refuses, writing no log, a dirty worktree (a changed or an untracked file, even under `status.showUntrackedFiles=no`), a task with no `check` or `worktree` field, a worktree that is gone, an unknown or done task, and no task or two.
