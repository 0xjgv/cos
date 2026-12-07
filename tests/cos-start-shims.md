`tests/cos-start-shims.sh` (it sources `tests/cos-start.bash`) starts lead `a` and runs the shims on the PATH its launch passed, which starts with the packaged `cos/shims`.
The git shim refuses `git stash` in every spelling (a sibling worktree's stash kept),
names `git show <commit before the fix>:<path>` in its refusal,
passes `git stash list` and `git --help stash` through,
keeps an empty PATH component,
exits 127 when it is all of PATH,
runs the git after its own directory when a fake git ahead of it execs the shim,
and runs the rest.
The `gh` shim runs gh as the account that owns the `-R`/`--repo` or `GH_REPO` repo,
or else the worktree's origin,
and as before for a bare `gh`,
`gh auth`,
a caller's `GH_TOKEN` or `GITHUB_TOKEN`,
and `cos-gh`'s own gh when the URL's owner has no login,
and reaches the gh after its own directory through `cos-gh` when a fake gh ahead of it execs the shim.
A caller's exported variable named like each one the gh shim and `cos-gh` assign (read from their source) reaches the fake gh's `env` through `cos-gh`, as an extension, with the caller's value, the fake printing only those lines and the owner's token, and a failure naming only the variable;
with the git after the shim's directory a dispatcher that answers only while each holds the caller's value, gh runs as origin's owner, as that git run directly names origin.
In the environment the launch passed, a `git push` of a head with no passing `cos verify` record of the task's check (the task as `ledger show` gives it) is refused by cos's pre-push hook, and pushes once the record is there.
`tests/cos-start.bash` clears git's repository-local variables (`git rev-parse --local-env-vars`, `GIT_OBJECT_DIRECTORY` among them),
`GIT_CONFIG` and `GIT_NAMESPACE`,
reads no global or system config and starts each repository from an empty template,
so no git command of a test that sources it writes to a repository of the caller's.
