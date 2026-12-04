`cos verify [<task>]` runs a task's `check` at its worktree's HEAD in a clean worktree of the installed cos's own,
fetches origin's default branch as the base,
and records the verdict at that commit in `<state root>/verify/<sha>.json` (its output in `<sha>.<attempt>.log`, which only that record names, so no rerun writes over it).
No git command of its own, nor `ledger show`, nor the check, sees the caller's repository-local git variables (git's own list, `git rev-parse --local-env-vars`) or `GIT_NAMESPACE`, replace objects and the lead's sparse checkout are off, and its fetch writes no `FETCH_HEAD`.
When the base's tip has a `scripts/test.py` that takes `--list` (the new `scripts/test.py --list [--root <dir>]`, which prints each unit's name, runs nothing and writes no bytecode),
that runner,
run from the tip's checkout,
names the units the head must run before the check runs,
those of the merge-base's tree: a unit with no `ok` line,
a unit gone while the diff from the merge-base leaves its file alone,
no unit run,
or a tree the runner cannot list fails the head,
and a unit whose file the diff changes or deletes passes as removed in diff;
it lists the head's tree in a checkout of its own, not the check's;
a runner that predates `--list` (it exits 2 on argparse's `unrecognized arguments: --list`), or none, leaves the exit alone to judge.
A check that exits non-zero, moves HEAD, changes a tracked file or leaves a checkout whose HEAD or status git cannot read or cannot start on fails it too.
`cos evidence` reads that record at the PR head in place of `.cos/check/<head>.log` (`verify: <cmd> passed at <sha7> (<record>)`, else `verify: <why>; run cos verify`),
and so does `cos merge-verified`,
which waits on no record or a run in progress,
read by itself or on `cos evidence`'s verify line,
and lapses on a failed one or one of another command.
A record passes only while no run at its SHA is in progress,
read under a shared lock on its marker that no run can take meanwhile (a SHA with no marker, which a run makes before its record, reads `no record`),
and only when it is a pass throughout (verdict `pass`, exit 0, no why, no unit not run or dropped; an empty why reads `failed`).
`cos queue` lists a ready PR whose task has a `check` field and no passing record at its head as stalled, `not verified at <sha7>: <why>`, so the chief never asks it;
a passing record's removed units and the tests it skipped (summed over every runner the check ran), from the read that passed it, end the row's ask and the merge question's title as `(removed in diff: <units>; <n> tests skipped)`.
`cos check` still writes `.cos/check/<sha>.log` for development and the canary; nothing reads it as evidence.
The canary reruns a failed unit alone up to 3 times, and `cos doctor` calls it a defect only when all 3 failed; a record from before, with one rerun, is unknown until `rm <state root>/.canary/result.json` reruns the pass.
This changes the lead terms on every ledger: a lead runs `cos verify` in place of `cos check` before each push.
Rollout: after the deploy, the chief runs `cos verify <task>` once for each open PR's task, or every ready PR in every ledger drops to stalled at once;
a PR that forked before `--list` landed is audited by main's runner all the same;
`cos verify <task>` verifies the lead worktree's HEAD and refuses a dirty worktree, so the chief's run covers a PR whose worktree is clean at its PR head, and for any other the lead runs it.
Open risks: a head whose runner prints fake `ok` lines passes (the diff shows it);
the record is a file the lead's own Unix user can write, so a lead that forges one on purpose passes;
the base is fetched from origin as the lead's repo config names it;
the base is origin's default branch, so a stacked PR is audited against it;
a repo with no `origin/HEAD` is audited against origin's `main`, and refused when origin has none;
a remote whose default branch changed since the clone cached `origin/HEAD` is audited against the old one while it still exists;
two forks that share a head SHA share its record, so a pass under one's base runner passes the other's PR too, and with different checks each run replaces the other's record;
a SIGKILLed run leaves its worktrees under `<state root>/verify/work/` and its check's process group running, which a rerun at that SHA does not wait for, and records and their logs are never pruned, a replaced record's log included;
a base tip whose `scripts/test.py` is not cos's runner and does not refuse `--list` as argparse does lists whatever it prints, or fails to list, so every head fails;
the base tip's runner names the units for every open head, so a change on main to how it names them fails each head whose own runner still names them the old way until that head merges main;
a check that leaves a process in the background is judged on the output written by the time the check itself exits, and what that process writes later lands in the log unjudged, so `ok` lines it prints late fail the head;
a replace ref in the lead's repo reaches a unit that runs git itself, since `scripts/test.py` passes a unit only `PATH`, `LANG`, `LC_ALL` and `TMPDIR`;
a check that reapplies sparse checkout in the verification worktree narrows it again, since that worktree inherits the lead's `core.sparseCheckout`;
a check that needs a git config the caller passes in `GIT_CONFIG_COUNT` or `GIT_CONFIG_PARAMETERS` (`git -c`) runs without it;
and a lead on another machine writes its record there, not where `cos queue` reads it, so its PR stays stalled.
