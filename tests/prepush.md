`tests/prepush.sh`: a lead's `git push` (`cos/shims/git`, which asks `cos/bin/prepush.py scope` and, on `held`, gives the push `prepush.py` as git's config-defined pre-push hook `cos-push-hold-<the shim's pid>-<16 random hex digits>`) on a real repo with a bare remote,
this tree's `ledger` in a scratch `LEDGER_DIR`,
a scratch `COS_STATE` and `PATH=<tree>/cos/shims:<stubs>:$PATH` as `cos start` gives a lead.
It clears git's repository environment (`GIT_CONFIG` too) and its push helper's overrides (`in`, `git`, `as`, `role`),
and reads no global or system config,
so a caller's `GIT_DIR` or config file reaches none of its git commands and an `in` it exports points no push at its repository,
and each repository starts from an empty template,
each hook written as a new file,
so a caller's template cannot link a fixture hook to the caller's file.
Each script it writes reads the fixture's directory and tree from exported variables, quoted inside a body of its own, so it runs under a `TMPDIR` that holds a quote.
A task with a check field and a brief refuses a head with no passing `cos verify` record and no clean brief check, one line naming the local ref, the SHA, both reasons and both checks to run, and nothing reaches the remote;
so do the same head with cos under a path with a space and a quote, a `HEAD:refs/heads/<branch>` refspec and `-n --no-dry-run`.
A dry run of it (`--dry-run`, `-nv`) passes, leaves the remote unchanged and runs the repo's own pre-push hook, not cos's.
So does a push with `--recurse-submodules=only`, `--recurse-submodules only` or `--recurse-submodules=check --recu=only`, while a later `--recurse-submodules=check` or `--no-recurse-submodules` meets the refusal.
So does a push with `push.recurseSubmodules=only` in the repo's config, with `GIT_CONFIG` naming an empty file too, and with `--no-verify` or a git that says it is 2.53.
With the task's worktree gone, none named, or a plain directory inside the task's checkout, a push from the repo its `repo` field names passes and the remote moves, and an unready commit named with a newline is refused in one line, the newline escaped.
`--no-verify` and its prefix `--no-veri` are refused by the shim, a later `--verify` or `--no-no-v` undoes them (cos's hook refuses the head), and a push option that starts `--no-veri` (`-o --no-verification-note`) on a ready head pushes.
No config of the caller's turns cos's hook off or replaces it,
since none can name it,
from a caller that execs git so it knows the shim's pid (its own) and names the hook `cos-push-hold-<pid>`: `-c core.hooksPath=<dir>` or `/dev/null`,
`-c hook.<name>.enabled=false`,
`-c hook.<name>.command=true`,
`-c hook.<name>.event=`,
`--config-env=hook.<name>.enabled=<var>`,
a `-c include.path=` file and `GIT_CONFIG_COUNT` each still meet the refusal;
a hook of the caller's named `cos-push-hold-<pid>` keeps its command and runs.
The repo's own config hooks named `cos-push-hold` and `cos`, each for pre-push and reference-transaction, meet it too, and on the ready push below each runs for both events.
A verified head with no brief check is refused for the brief check alone, and names only the brief check to run.
A ready head pushes once the repo's own pre-push hook passes too, and that hook gets git's argv and stdin; when it fails, the push fails.
A caller's exported variable named like each one the shims assign (read from their source) reaches a config hook of the repo's and the fake gh's `env` (as an extension) with the caller's value, each printing only those lines and a failure naming only the variable;
with the git after the shim a dispatcher that runs git only while each holds the caller's value, a ready head pushes (the shim's `git version` saw them so) and an unready commit is refused (so did `prepush.py scope`).
The shim reads git's version as numbers: 2.54, 2.54.0, 2.59.9, 2.60.1, 2.100.0, 3.0.0 and 10.1 push a ready head, while 2.53.0, 2.6.0, 2.10.0, 2.5.4, 1.99.0, `x` and no version are refused.
An unready commit pushed to a remote named `scope` is refused, so that name reaches cos's hook as git's argument, not as its mode.
A ready branch whose name has a no-break space, a ready commit named with ASCII spaces (`HEAD@{0 seconds ago}:<ref>`) or with a newline in its name, and an annotated tag of a ready commit push.
A tag of an unready commit that a replace ref shows as a tag of a ready one is refused at the unready commit, and a tag of a tree pushes.
A refspec push checks its source's commit, not HEAD's, both ways; a matching push (`git push origin :`, `push.default=matching`) checks every branch it sends, and one unready branch holds them all.
A delete (`:<branch>`, `-d`, `--delete`) pushes for a task readiness holds, and a delete and a tag of a tree beside an unready commit in one push leave one refusal, the commit's, and the remote as it was.
`gh pr create`'s own push, through the gh shim and a fake gh that pushes with the git on its PATH, is held until the head is ready, and so are `gh -R o/r pr create`'s and `gh --repo o/r pr new`'s;
the fake's `gh stash`, as an extension might run `git stash` in a scratch repository of its own, stashes, since cos/shims is off its PATH.
A push with `COS_ROLE` other than `lead` (a unit under `scripts/test.py`, whose `LEDGER_AS` and `LEDGER_DIR` are junk) and a lead's push from another repository than its task's worktree (a test's scratch repository) are not held, while the lead's unready head still is.
From that scratch repository `--no-verify` and a git that says it is 2.53 push, while `--no-verify` with `-C` the task's worktree, and a 2.53 git in the worktree, are refused;
`git push -h`, `-vh`, `--help-all`, `--git-completion-helper`, `--git-completion-helper-all` and `--help` (through a man viewer that echoes the page) with that git reach git.
The git dir named in another case, on a case-insensitive disk, is the task's repository, and a bare repository whose name ends in a space is not the one without that space;
a push from the bare repository named as the task's worktree is refused, and one from the bare repository that holds the directory named as its worktree passes.
With no `python3` on `PATH` a lead's unready head pushes, and so does one whose ledger shows fields that are no dict, or a worktree that is no string or holds a NUL or a lone surrogate, for which `prepush.py scope` prints nothing, not even an error, and `prepush.py hook` passes an unready head.
A task with a check field and no brief is held to its record alone, its refusal naming only `cos verify`; dropped, it is not held.
A superproject with `--recurse-submodules=on-demand` and a submodule commit no check covers: git runs the submodule's push with cos's hook too, which passes it, and holds the superproject's unready head; once that head is verified both remotes move.
A task with neither field pushes and pushes with `--no-verify`, and so does an all-digit task, which `ledger show` reads as an inbox item.
A `LEDGER_AS` that names no task in a ledger with tasks pushes.
A ledger with no `events.jsonl` and one that cannot be read pass an unready push of a task with a check field from its worktree, the remote moving, and the shim passes `--no-verify` while the ledger cannot be read.
A ledger that gives no answer (a fake that sleeps 90 s, its push run beside the rest in a process group that the test's exit ends on every path) passes the push once 30 s are up, in under 60 s.
A chief's push (`COS_ROLE=chief`) reads no ledger, and pushes and deletes.
With no `LEDGER_AS` the push reads no ledger and the repo's own hook (its relative `core.hooksPath`) runs; a lead's push runs that hook too.
