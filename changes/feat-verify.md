`cos verify [<task>]` runs a task's `check` at its worktree's HEAD in a clean worktree of the installed cos's own, fetches origin's default branch as the base, and records the verdict at that commit in `<state root>/verify/<sha>.json` (its output in `<sha>.log`).
No git command of its own, nor the check, sees the caller's repository-local git variables (`GIT_DIR`, `GIT_INDEX_FILE` and the like), replace objects and the lead's sparse checkout are off, and its fetch writes no `FETCH_HEAD`.
When the base has a `scripts/test.py` whose text holds `--list` (the new `scripts/test.py --list [--root <dir>]`, which prints each unit's name and runs nothing),
the base's runner names the units the head must run before the check runs,
those of the head's merge-base with the base: a unit with no `ok` line,
a unit gone while the diff from the merge-base leaves its file alone,
no unit run,
or a tree the runner cannot list fails the head,
and a unit whose file the diff changes or deletes passes as removed in diff.
A check that exits non-zero, moves HEAD or changes a tracked file fails it too.
`cos evidence` reads that record at the PR head in place of `.cos/check/<head>.log` (`verify: <cmd> passed at <sha7> (<record>)`, else `verify: <why>; run cos verify`),
and so does `cos merge-verified`,
which waits on no record or a run in progress,
read by itself or on `cos evidence`'s verify line,
and lapses on a failed one or one of another command.
A record passes only while no run at its SHA is in progress and only when it is a pass throughout (verdict `pass`, exit 0, no why, no unit not run or dropped).
`cos queue` lists a ready PR whose task has a `check` field and no passing record at its head as stalled, `not verified at <sha7>: <why>`, so the chief never asks it;
a passing record's removed units and the tests it skipped (summed over every runner the check ran) end the row's ask and the merge question's title as `(removed in diff: <units>; <n> tests skipped)`.
`cos check` still writes `.cos/check/<sha>.log` for development and the canary; nothing reads it as evidence.
The canary reruns a failed unit alone up to 3 times, and `cos doctor` calls it a defect only when all 3 failed; a record from before, with one rerun, is unknown until `rm <state root>/.canary/result.json` reruns the pass.
This changes the lead terms on every ledger: a lead runs `cos verify` in place of `cos check` before each push.
Rollout: after the deploy, the chief runs `cos verify <task>` once for each open PR's task, or every ready PR in every ledger drops to stalled at once;
`cos verify <task>` verifies the lead worktree's HEAD and refuses a dirty worktree, so the chief's run covers a PR whose worktree is clean at its PR head, and for any other the lead runs it.
Open risks: a head whose runner prints fake `ok` lines passes (the diff shows it);
the record is a file the lead's own Unix user can write, so a lead that forges one on purpose passes;
the base is fetched from origin as the lead's repo config names it;
the base is origin's default branch, so a stacked PR is audited against it;
a repo with no `origin/HEAD` is audited against origin's `main`, and refused when origin has none;
a remote whose default branch changed since the clone cached `origin/HEAD` is audited against the old one while it still exists;
two forks that share a head SHA share its record, so a pass under one's base runner passes the other's PR too, and with different checks each run replaces the other's record;
a SIGKILLed run leaves its worktrees under `<state root>/verify/work/` and its check's process group running, which a rerun at that SHA does not wait for, and records are never pruned;
and a lead on another machine writes its record there, not where `cos queue` reads it, so its PR stays stalled.
