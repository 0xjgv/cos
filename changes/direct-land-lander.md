`cos land` lands a change the human approved on the cos repo's `main` with no PR: `cos serve` on the orchestrator runs `cos land --pass` each minute and on `cos land`'s wake, in a thread of its own.
A pass takes each approved head H in decision order, builds L, `main`'s tip B merged with H, runs the entry's check at L, and pushes L with `--force-with-lease=refs/heads/main:<B>`, so `main` moves from B to L or not at all.
A pass reads the ledger before the remote.
Right before the push it reads the remote, GitHub, the task's board row, `machine.json` and git's url rewrites again, network first and local last, so a `main` moved, a rewrite, a pull request, a hold or an `--off` during the check stops it, and the lease refuses a push onto a `main` moved since.
The opt-in is the human's, and it is not done yet, so nothing lands until the human runs `cos machine --write --land 0xjgv/cos --remote <url> --check <command> --ledger <dir>` from their own terminal on the orchestrator;
it refuses every other repo and any agent session, and `cos machine --write --land 0xjgv/cos --off` takes the repo out.
A candidate is the human's approval (`ledger decide ... --pr <compare key>`) of a ready item at a full head of a task, under a compare key that names that task;
it is built, checked and pushed only while the task is open and its `pr` is that key, and otherwise, once its head is in `main` with no outcome, it is recorded `landed`, from the key, task and head the decision recorded, and nothing else is done for it.
Each approval q gets its outcome in the task's `land_<q>`,
ending in `#<n>`,
the retry it answers,
written before the human's pop-up with `ledger set --if` on each field of the task's row the pass read (its `pr` and `land_<q>`, and for one it may still build, its state, `held` and `after`),
and `told_<q>` after it.
`cos land` prints each approval's state and wakes the loop; `cos land --retry <task>`, the human's alone, releases a failed landing for the next pass, and only the failure it read.
`verify.run_at` runs that check at L in a checkout and process group of its own, bounded by `COS_LAND_CHECK_MIN` (12) minutes, without `GH_TOKEN`, `GITHUB_TOKEN`, `SSH_AUTH_SOCK` or `GIT_ASKPASS`;
it fails a check that moves HEAD from L or changes a tracked file, as `cos verify` does, and removes the checkout only once the check's group is gone.
Its record goes in the lander's own store, `<state root>/land/0xjgv-cos/checks/<n>/<L>.json` for retry n, never in `cos verify`'s, so no PR gate reads it, and a pass takes the record there whatever its verdict: only `cos land --retry` runs the check at L again.
`python3 cos/bin/change.py read <compare key>` now reads a land change's state, from git and the land ledger with no GitHub call, on the machine that enrolls the repo, and gives none elsewhere.
It reads `MERGED` only once the branch's current tip is in `main`, `CLOSED` for a dropped task whose tip is not, flags `conflict` and `ci-failed` alone, and never reads ready to merge; a later read after its merge is stored, not set aside as a merged PR's is.
`cos evidence`,
`cos start --recover` and `cos board --live` read it there too,
`Poller.add` takes a compare key,
and the Poller reads compare keys in a step of their own,
last in its tick,
after it sends the PRs' observations and promotes its branches,
so a land read never spends,
fails or delays a PR read or a branch's promotion.
A compare key's stored read never ends another task's `after=` in `cos queue` or the board, as on `main`: only its task's end does, while `cos land` counts its branch's tip in `main`.
`cos close` still refuses a compare key, now before it reads one: `<key> is a compare key; cos close closes a PR's task alone`.
One case is weaker than a PR merge: a branch push or a pull request of the branch that completes between the lander's final read and its push lets the approved head land, where `cos decide`'s `--match-head-commit` refuses that merge today.
An outcome the lander observes (`landed` by ancestry, `superseded`, `refused:pr`), at its first read or its final one, is written from that read of the remote and GitHub, so a head another session lands on `main` after it may be recorded `superseded` or `refused:pr`, not `landed`.
Only the approved content lands, and the new head needs its own approval.
