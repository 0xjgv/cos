`tests/prepush.sh`: a lead's `git push` (`cos/shims/git`, which gives it `cos/bin/prepush.py` as git's config-defined pre-push hook `cos-push-hold-<the shim's pid>`) on a real repo with a bare remote,
this tree's `ledger` in a scratch `LEDGER_DIR`,
a scratch `COS_STATE` and `PATH=<tree>/cos/shims:<stubs>:$PATH` as `cos start` gives a lead.
It clears git's repository environment (`GIT_CONFIG` too) and its push helper's overrides (`in`, `git`, `as`, `role`),
and reads no global or system config,
so a caller's `GIT_DIR` or config file reaches none of its git commands and an `in` it exports points no push at its repository,
and each repository starts from an empty template,
each hook written as a new file,
so a caller's template cannot link a fixture hook to the caller's file.
A task with a check field and a brief refuses a head with no passing `cos verify` record and no clean brief check, one line naming the local ref, the SHA, both reasons and both checks to run, and nothing reaches the remote;
so do the same head with cos under a path with a space and a quote, a `HEAD:refs/heads/<branch>` refspec and `-n --no-dry-run`.
A dry run of it (`--dry-run`, `-nv`) passes, leaves the remote unchanged and runs the repo's own pre-push hook, not cos's.
So does a push with `--recurse-submodules=only`, `--recurse-submodules only` or `--recurse-submodules=check --recu=only`, while a later `--recurse-submodules=check` or `--no-recurse-submodules` meets the refusal.
A task whose worktree path has a newline, gone, is refused in one line, the newline escaped, on a push from its `repo`.
`--no-verify` and its prefix `--no-veri` are refused by the shim, a later `--verify` or `--no-no-v` undoes them (cos's hook refuses the head), and a push option that starts `--no-veri` (`-o --no-verification-note`) on a ready head pushes.
No config of the caller's turns cos's hook off or replaces it,
from a caller that execs git so it knows the hook's name (the shim's pid is its own): `-c core.hooksPath=<dir>` or `/dev/null`,
`-c hook.<name>.enabled=false`,
`-c hook.<name>.command=true`,
`-c hook.<name>.event=`,
`--config-env=hook.<name>.enabled=<var>`,
a `-c include.path=` file and `GIT_CONFIG_COUNT` each still meet the refusal.
The repo's own config hooks named `cos-push-hold` and `cos`, each for pre-push and reference-transaction, meet it too, and on the ready push below each runs for both events.
A caller's exported variable named like each one the shims assign (read from their source) reaches a config hook of the repo's on that push, and the fake gh's `env` (as an extension), with the caller's value.
A verified head with no brief check is refused for the brief check alone, and names only the brief check to run.
A ready head pushes once the repo's own pre-push hook passes too, and that hook gets git's argv and stdin; when it fails, the push fails.
A ready head pushes to a remote named `--exempt`, and input the hook cannot read as git's records is refused, naming `git push origin HEAD:refs/heads/<branch>`.
A ready branch whose name has a no-break space, a ready commit named with ASCII spaces (`HEAD@{0 seconds ago}:<ref>`) or with a newline in its name, and an annotated tag of a ready commit push.
A tag of an unready commit that a replace ref shows as a tag of a ready one is refused at the unready commit, and a tag of a tree is refused as pointing at no commit, with passing receipts at its SHA too.
A refspec push checks its source's commit, not HEAD's, both ways; a matching push (`git push origin :`, `push.default=matching`) checks every branch it sends, and one unready branch holds them all.
A delete (`:<branch>`, `-d`, `--delete`) is refused for a task readiness holds.
`gh pr create`'s own push, through the gh shim and a fake gh that pushes with the git on its PATH, is held until the head is ready, and so are `gh -R o/r pr create`'s and `gh --repo o/r pr new`'s;
the fake's `gh stash`, as an extension might run `git stash` in a scratch repository of its own, stashes, since cos/shims is off its PATH.
A push with `COS_ROLE` other than `lead` (a unit under `scripts/test.py`, whose `LEDGER_AS` and `LEDGER_DIR` are junk) and a lead's push from another repository than its task's worktree (a test's scratch repository) are not held, while the lead's unready head still is.
Nor is one from that scratch repository once the task's worktree is gone.
From that scratch repository `--no-verify` and a git that says it is 2.53 push, while `--no-verify` with `-C` the task's worktree, and a 2.53 git in the worktree, are refused; `git push -h`, `-vh` and `--help` (through a man viewer that echoes the page) with that git reach git.
The git dir named in another case, on a case-insensitive disk, is the task's repository, and a bare repository whose name ends in a space is not the one without that space.
A task with a check field and no brief is held to its record alone, its refusal naming only `cos verify`.
A task with neither field pushes, deletes and pushes with `--no-verify`, and an all-digit task id is read as that task.
A `LEDGER_AS` that names no task in a ledger with tasks pushes.
A ledger with no `events.jsonl` (`it has no events`),
one that cannot be read,
and one that gives no answer in 30 s (a fake that sleeps, its push run beside the rest in a process group that the test's exit ends on every path) hold the push,
and the shim refuses `--no-verify` while the ledger cannot be read;
a push of what the remote has, for which git gives no ref update, passes with no `events.jsonl`, and a ledger holding only a request pushes.
A chief's push (`COS_ROLE=chief`) reads no ledger, and pushes and deletes.
With no `LEDGER_AS` the push reads no ledger and the repo's own hook (its relative `core.hooksPath`) runs; a lead's push runs that hook too.
