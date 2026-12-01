Two chiefs can run for one repo, each on its own ledger: with no `LEDGER_DIR`, `cos chief --harness <h>` takes `cos-<repo dir>` unless a chief on another harness recorded it first, then `cos-<repo dir>.<h>`, so its inbox, `chief.json` and board are its own and no item reaches the other chief.
A second chief on the same harness is still refused; the harness is the product rule, and the ledger split is what makes it safe.
`cos chief` now finds its default ledger under `COS_STATE` when set, as the rest of cos does.
`cos start` refuses a branch that an open task in any ledger of the repo holds, naming the task and its ledger, since wt-impl would put both leads in one worktree.
