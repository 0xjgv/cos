`cos check` runs a lead's `check`, the repo's one CI check that `cos start --check "<cmd>"` records on its task (`make test` in cos), at the worktree's clean `HEAD`, and writes `.cos/check/<sha>.log` with the SHA, tree, command, host, output, exit and wall time.
`cos evidence` refuses a PR head with no passing log for the task's `check`; a task without one behaves as before.
The lead terms have a lead run `cos check` before every push, so CI need not run on each one, since GitHub Actions minutes on a private repo run out.
A passing log proves the check on the lead's Mac, not on CI's Linux.
`test.yml` cancels a pull request's run when a newer push arrives, and skips draft pull requests.
