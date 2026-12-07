`tests/prepush.sh`: a lead's `git push` (`cos/shims/git`, which gives it `cos/bin/prepush.py` as git's config-defined pre-push hook `cos-push-hold`) on a real repo with a bare remote,
this tree's `ledger` in a scratch `LEDGER_DIR`,
a scratch `COS_STATE` and `PATH=<tree>/cos/shims:<stubs>:$PATH` as `cos start` gives a lead.
It clears git's repository environment first, so a caller's `GIT_DIR` reaches none of its git commands.
A task with a check field and a brief refuses a head with no passing `cos verify` record and no clean brief check, one line naming the local ref, the SHA, both reasons and both checks to run, and nothing reaches the remote;
so do the same head with cos under a path with a space and a quote, a `HEAD:refs/heads/<branch>` refspec and `-n --no-dry-run`.
A dry run of it (`--dry-run`, `-nv`) passes, leaves the remote unchanged and runs the repo's own pre-push hook, not cos's.
A task whose worktree path has a newline, gone, is refused in one line, the newline escaped.
`--no-verify` and its prefix `--no-veri` are refused by the shim, a later `--verify` or `--no-no-v` undoes them (cos's hook refuses the head), and a push option that starts `--no-veri` (`-o --no-verification-note`) on a ready head pushes.
No config of the caller's turns cos's hook off or replaces it: `-c core.hooksPath=<dir>` or `/dev/null`,
`-c hook.cos-push-hold.enabled=false`,
`-c hook.cos-push-hold.command=true`,
`-c hook.cos-push-hold.event=`,
`--config-env=hook.cos-push-hold.enabled=<var>`,
a `-c include.path=` file,
`GIT_CONFIG_COUNT` and the repo's own `hook.cos-push-hold.*` each still meet the refusal.
A verified head with no brief check is refused for the brief check alone, and names only the brief check to run.
A ready head pushes once the repo's own pre-push hook passes too, and that hook gets git's argv and stdin; when it fails, the push fails.
A ready branch whose name has a no-break space, a ready commit named with ASCII spaces (`HEAD@{0 seconds ago}:<ref>`) or with a newline in its name, and an annotated tag of a ready commit push.
A tag of an unready commit that a replace ref shows as a tag of a ready one is refused at the unready commit, and a tag of a tree is refused as pointing at no commit, with passing receipts at its SHA too.
A refspec push checks its source's commit, not HEAD's, both ways; a matching push (`git push origin :`, `push.default=matching`) checks every branch it sends, and one unready branch holds them all.
A delete (`:<branch>`, `-d`, `--delete`) is refused for a task readiness holds.
`gh pr create`'s own push, through the gh shim and a fake gh that pushes with the git on its PATH, is held until the head is ready.
A push with `COS_ROLE` other than `lead` (a unit under `scripts/test.py`, whose `LEDGER_AS` and `LEDGER_DIR` are junk) and a lead's push from another repository than its task's worktree (a test's scratch repository) are not held, while the lead's unready head still is.
From that scratch repository `--no-verify` and a git that says it is 2.53 push, while `--no-verify` with `-C` the task's worktree, and a 2.53 git in the worktree, are refused.
The git dir named in another case, on a case-insensitive disk, is the task's repository, and a bare repository whose name ends in a space is not the one without that space.
A task with a check field and no brief is held to its record alone, its refusal naming only `cos verify`.
A task with neither field pushes, deletes and pushes with `--no-verify`, and an all-digit task id is read as that task.
A `LEDGER_AS` that names no task in a ledger with tasks pushes.
A ledger with no `events.jsonl`, one that cannot be read, and one that gives no answer in 30 s (a fake that sleeps, its push run beside the rest in a process group that the test's exit ends on every path) hold the push, and the shim refuses `--no-verify` while the ledger cannot be read.
A chief's push (`COS_ROLE=chief`) reads no ledger, and pushes and deletes.
With no `LEDGER_AS` the push reads no ledger and the repo's own hook (its relative `core.hooksPath`) runs; a lead's push runs that hook too.
