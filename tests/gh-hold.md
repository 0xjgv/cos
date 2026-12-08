`tests/gh-hold.sh`: the gh shim's hold (`cos/bin/prhold.py`) as a lead runs gh, the packaged `cos/shims` first on `PATH`, then a stub `ledger` and a fake gh that prints what ran and as whom, on a real repo with a linked worktree.
Before its first git command the fixture clears every exported `GIT_*` variable, reads no global or system git config and uses no template, so git reads only the fixture's repositories.
It sets `PYTHONDONTWRITEBYTECODE` and clears `PYTHONPYCACHEPREFIX`, which the check, run with `-I`, reads neither of.
Its task is the one `ledger show --json` gives for a task `cos start` made: id and lead `lead-a`, with a check field.
In its task's worktree, at a head with no `cos verify` record, `gh pr create` (draft too, from a subdirectory too), `gh pr new` and a bare `gh pr ready` exit 1 without running gh, naming `not verified at <sha7>: no record` and `cos verify`;
so they do under a caller's `GH_TOKEN` or `GITHUB_TOKEN`, with an origin that routes gh through `cos-gh`, and under an exported `SHELLOPTS` of `nounset` or `errexit` (which `/bin/sh` reads where it is bash, as on macOS);
and so they do with a `sitecustomize` and a `json` module on `PYTHONPATH`, or a venv's `python3` whose site-packages holds a `sitecustomize`, none of which runs.
`gh pr create` with `-R`/`--repo` (alone, after `=`, attached or in a short cluster),
`-H`/`--head`,
`--dry-run` or `--help`,
or with `GH_REPO` set,
`gh pr ready` with a PR number,
URL,
branch or `--undo`,
and `gh pr view`,
`gh pr edit`,
`gh api` and the rest run gh as origin's owner,
as before,
with gh's own exit status;
under either `SHELLOPTS` a bare `gh`, `gh version` and `gh auth status` reach gh.
Out of scope gh runs and nothing reaches stderr: no `LEDGER_AS`,
a name the ledger does not know,
a ledger that fails,
a task whose lead is another or none or whose id is another,
a task done,
dropped,
in a state the ledger lacks or in none,
a request carrying a check and a worktree,
a relative worktree run from the folder it names,
a bare repository recorded as the worktree and run in,
another checkout of the repo,
another checkout whose `core.worktree` names the task's worktree (git there finds that worktree as its root, but its own HEAD),
and any gh run with `GIT_DIR`,
`GIT_WORK_TREE` or `GIT_COMMON_DIR` set (the task's worktree with another checkout's, or another checkout with the task worktree's),
or set empty,
as `GH_REPO` set empty,
under a git that takes an empty one as unset;
a worktree recorded through a symlink is the same folder, so it is held.
A `COS_HUNG_MIN` that does not parse prints nothing with no `LEDGER_AS`, with `--help` or out of scope.
A task with a brief is held until a brief check at the head reads clean: with a passing record the refusal names only `rules not checked at <sha7>: .cos/brief-check/<head>.md is missing` and the brief check,
and with a failed record whose reason holds a newline,
an escape sequence and U+061C it names both gates,
both remedies,
and shows that reason escaped on one line.
At a ready head gh runs,
under either `SHELLOPTS` too,
as the caller's `GH_TOKEN` under one and as origin's owner with an origin,
its stdin left to gh while the ledger reads its own,
and with the environment `gh pr view` gets (each variable's name, and the values of those the test sets, so no caller's value lands in a file or a failure).
Once the call is in scope a check that cannot finish runs gh and prints one line,
`cos: gh pr create not checked for readiness: <cause>`: git gives no HEAD (a worktree with no commit, a git that answers with nothing or a 7-character id, or one that fails, named by its last line on stderr that is not blank, escaped, else `git gave no HEAD`, a line holding U+2028 kept whole),
`COS_HUNG_MIN` does not parse,
or a SIGINT to the check alone while git reads HEAD (`interrupted`).
With a fake `python3` in the check's place,
the shim runs it only with `LEDGER_AS` set,
on no stdin (one that reads a line leaves `gh pr create -F -` its body),
shows its stdout on stderr and never its stderr,
and refuses gh on its exit 3 alone,
under `errexit` too: any other exit,
a kill included (which a shell may report on a line of its own),
runs gh.
The whole check answers within 30 s, the two cases run at once, each within 60 s: a ledger that gives no answer, before scope, runs gh with nothing printed, and a FIFO at the head's `cos verify` marker, after scope, runs gh with `gave no answer in 30 s`.
Past 60 s the test lets the FIFO's reader through, so a check with no bound fails there instead of hanging.
