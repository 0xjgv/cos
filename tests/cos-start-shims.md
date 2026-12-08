`tests/cos-start-shims.sh` (it sources `tests/cos-start.bash`) starts lead `a` and runs the shims on the PATH its launch passed, which starts with the packaged `cos/shims`.
Before it sources `tests/cos-start.bash` it clears every exported `GIT_*` variable, reads no global or system git config and uses no template, so git reads only the fixture's repositories, and it sets `PYTHONDONTWRITEBYTECODE` and clears `PYTHONPYCACHEPREFIX`.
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
In the environment the launch passed,
`gh pr create` in the task's worktree (the task as `ledger show --json` gives the one `cos start` made: led by `a`, with a check and a brief) is refused at a head with no `cos verify` record and no brief check,
naming both,
runs from another checkout,
and runs in the worktree once the head has a passing record and a clean brief check,
as the origin's owner once the worktree has an origin.
