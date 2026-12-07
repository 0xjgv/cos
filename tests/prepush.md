`tests/prepush.sh`: a lead's `git push` (`cos/shims/git`, then the pre-push hook `cos/hooks/pre-push`, which runs `cos/bin/prepush.py`) on a real repo with a bare remote,
this tree's `ledger` in a scratch `LEDGER_DIR`,
a scratch `COS_STATE` and `PATH=<tree>/cos/shims:<stubs>:$PATH` as `cos start` gives a lead.
A task with a check field and a brief refuses a head with no passing `cos verify` record and no clean brief check, one line naming the local ref, the SHA, both reasons and both checks to run, and nothing reaches the remote or the repo's own pre-push hook;
so do a `HEAD:refs/heads/<branch>` refspec, a push whose `-c include.path=` file sets `core.hooksPath`, and `-n --no-dry-run`.
A dry run of it (`--dry-run`, `-nv`) passes, leaves the remote unchanged and runs the repo's own pre-push hook, not cos's.
A task whose worktree path has a newline, gone, is refused in one line, the newline escaped.
`--no-verify` and its prefix `--no-veri`, and a caller's `core.hooksPath` (`-c` in either case, `--config-env` in both forms), are refused by the shim, while a push option that starts `--no-veri` (`-o --no-verification-note`) on a ready head pushes.
A verified head with no brief check is refused for the brief check alone, and names only the brief check to run.
A ready head pushes once the repo's own pre-push hook passes too, and that hook gets git's argv and stdin; when it fails, the push fails.
A ready branch whose name has a no-break space, a ready commit named with ASCII spaces (`HEAD@{0 seconds ago}:<ref>`) and an annotated tag of a ready commit push; a tag of a tree is refused, as pointing at no commit.
A refspec push checks its source's commit, not HEAD's, both ways; a matching push (`git push origin :`, `push.default=matching`) checks every branch it sends, and one unready branch holds them all.
A delete (`:<branch>`, `-d`, `--delete`) is refused for a task readiness holds.
`gh pr create`'s own push, through the gh shim and a fake gh that pushes with the git on its PATH, is held until the head is ready.
A task with a check field and no brief is held to its record alone, its refusal naming only `cos verify`.
A task with neither field pushes and deletes, and an all-digit task id is read as that task.
A `LEDGER_AS` that names no task holds the push, and so do a ledger with no `events.jsonl`, one that cannot be read, and one that gives no answer in 30 s (a fake that sleeps, its push run beside the rest).
A chief's push (`COS_ROLE=chief`) reads no ledger, and pushes and deletes.
A push with `COS_ROLE` other than `lead` (a unit under `scripts/test.py`, whose `LEDGER_AS` and `LEDGER_DIR` are junk) and a lead's push from another repository than its task's worktree (a test's scratch repository) are not held, while the lead's unready head still is.
With no `LEDGER_AS` the push reads no ledger and the repo's own hook (its relative `core.hooksPath`) runs.
A lead's push chains to that hook, not the one left in `.git/hooks`.
It chains to the hook in a hooks dir whose name ends in a space, not the one without that space, and runs a hook with no `#!` line with `/bin/sh`, as git does.
A repo whose hooks dir is cos's own pushes, its hook not run again (a `python3` that fails inside cos's hook shows it).
