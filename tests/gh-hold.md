`tests/gh-hold.sh`: the gh shim's hold (`review_queue.py gh-hold`) as a lead runs gh, the packaged `cos/shims` first on `PATH`, then a stub `ledger` and a fake gh that prints what ran and as whom, on a real repo with a linked worktree.
The fixture reads no global or system git config, starts each repository from an empty template, and clears the caller's repository-local git variables (`git rev-parse --local-env-vars`, listed after that config is off, the listing's status checked), `GIT_CONFIG` and `GIT_NAMESPACE`.
In its task's worktree, at a head with no `cos verify` record, `gh pr create` (draft too, from a subdirectory too), `gh pr new` and a bare `gh pr ready` exit 1 without running gh, naming `not verified at <sha7>: no record` and `cos verify`;
so they do under a caller's `GH_TOKEN` or `GITHUB_TOKEN` and with an origin that routes gh through `cos-gh`.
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
with gh's own exit status.
Out of scope gh runs and nothing reaches stderr: no `LEDGER_AS`,
a name the ledger does not know,
a task done,
dropped,
in a state the ledger lacks or in none,
a request carrying a check and a worktree,
a relative worktree run from the folder it names,
a bare repository recorded as the worktree and run in,
and another checkout of the repo;
a worktree recorded through a symlink is the same folder, so it is held.
A task with a brief is held until a brief check at the head reads clean: with a passing record the refusal names only `rules not checked at <sha7>: .cos/brief-check/<head>.md is missing` and the brief check,
and with a failed record whose reason holds a newline,
an escape sequence and U+061C it names both gates,
both remedies,
and shows that reason escaped on one line.
At a ready head gh runs, its stdin left to gh while the ledger reads its own, and with the environment `gh pr view` gets.
A hold that cannot judge runs gh and prints one line naming the cause: a ledger that fails or gives no answer in 30 s (gh runs within 60 s),
a worktree with no commit,
a lock call that fails inside the readiness check (a `sitecustomize` on `PYTHONPATH` makes `fcntl.flock` raise `ENOLCK`),
and a `python3` that crashes.
