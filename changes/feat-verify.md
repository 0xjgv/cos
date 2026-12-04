`cos verify [<task>]` runs a task's `check` at its worktree's HEAD in a clean worktree of the installed cos's own, fetches origin's default branch as the base, and records the verdict at that commit in `<state root>/verify/<sha>.json` (its output in `<sha>.log`).
When the base has a `scripts/test.py` that lists units (the new `scripts/test.py --list [--root <dir>]`, which prints each unit's name and runs nothing),
the base's runner names the units the head must run,
those of the head's merge-base with the base: a unit with no `ok` line,
a unit gone while the diff from the merge-base leaves its file alone,
or no unit run fails the head,
and a unit whose file the diff changes or deletes passes as removed in diff.
`cos evidence` reads that record at the PR head in place of `.cos/check/<head>.log` (`verify: <cmd> passed at <sha7> (<record>)`, else `verify: <why>; run cos verify`),
and so does `cos merge-verified`,
which waits on no record or a run in progress and lapses on a failed one or one of another command.
`cos queue` lists a ready PR whose task has a `check` field and no passing record at its head as stalled, `not verified at <sha7>: <why>`, so the chief never asks it, and a passing record's removed units end the row's ask as `(removed in diff: <units>)`.
`cos check` still writes `.cos/check/<sha>.log` for development and the canary; nothing reads it as evidence.
This changes the lead terms on every ledger: a lead runs `cos verify` in place of `cos check` before each push.
Rollout: after the deploy, the chief runs `cos verify <task>` once for each open PR's task, or every ready PR in every ledger drops to stalled at once.
Open risks: a head whose runner prints fake `ok` lines passes (the diff shows it);
the record is a file the lead's own Unix user can write, so a lead that forges one on purpose passes;
the base is fetched from origin as the lead's repo config names it;
the base is origin's default branch, so a stacked PR is audited against it;
a repo with no `origin/HEAD` is audited against origin's `main`, and refused when origin has none;
a SIGKILLed run leaves its worktrees under `<state root>/verify/work/`, and records are never pruned;
and a lead on another machine writes its record there, not where `cos queue` reads it, so its PR stays stalled.
