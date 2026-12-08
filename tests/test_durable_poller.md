`tests/test_durable_poller.py`: the poll loop through `tests/durable_harness.py` with `COS_POLL_S=1`,
a stub `gh` answering the batched GraphQL from per-PR and per-branch fixtures and a stub `ledger`: `Poller.add` and two `Poller.start`s making one chain of `tick` slots,
an emptied poller stopping it,
a stale `tick` ignored and a new `add` restarting it at the next slot;
one `PR.observe` per PR per slot carrying `prstate.github_facts`' facts, its cycle and its idempotency key;
a GitHub outage retried, then skipped with no `observe` while the next tick still comes;
a branch promoted to the PR at its subscriber's push, its subscribers landing on the PR in order, the Branch keeping only the PR's URL and its tree key swapped for the PR's;
a reused branch promoted to its new PR, not the older merged one;
a branch with no open PR promoted to the merged PR the poller reads at its push, and not to one at another sha;
`Branch.prune` clearing a branch a week past its last push and keeping a live one;
a PR leaving the poller when it closes, a reopen with no push not read, a push bringing it back through its branch, promoted and read open, and a `PR.subscribe` with nothing new reading it again after it closed once more;
an ended PR added again read once and removed;
`Branch.promote` refusing another repo's PR;
with `COS_POLL_S=60` and `COS_POLL_HOT_S=1`,
an owner read again at the hot delay for a PR with a check running or a head committed now,
at the cold one for an idle PR,
at the hot one for a branch with no PR pushed now and the cold one for a branch pushed 31 minutes ago,
and a wake held to settle on a cold owner read again at the hot delay (`Poller.hurry`) and sent once.
With `COS_ACK_S=600`, so the session holds each WAKE unacked as a lead at work does, and `baseRefOid` held at `b0` as GitHub holds a conflicting PR's, a conflicting PR whose base branch's head moves to `b1`, `b2` and `b3` is woken once per head, each packet's `conflict:` line naming it;
a PR with a failed check and no conflict whose base head moves the same way is woken once, for the check, and its `PR.last` reads `base_sha` `b3`.
A PR whose only red check GitHub never started for billing wakes nobody over two reads and reads `BLOCKED`; a real failure beside it wakes once, for that check alone.
`LandReadTests`: compare keys in the Poller of `0xjgv`, read by `land.facts` from a bare remote the harness's `machine.json` enrolls, the ledger the worktree's own, which the endpoint and the test's tasks both run through the harness's shim, so the class needs no `ledger` on PATH.
`Poller.add` takes a compare key in its canonical form alone.
One `PR.observe` per slot carries a compare key's land facts while the PR beside it fails its GitHub read and is not observed; with its branch gone and GitHub back, the PR is read, the compare key is not, and its `PR.last` keeps its last read.
A compare key and a PR, each read merged, end and leave the Poller;
added again, the compare key read open at a newer tip of its branch has that read stored, is open again (a `PR.prune` at its old end clears nothing) and stays in the Poller, while the PR read open at a new head keeps its merged read and its end.
A batch whose PR and compare key both fail retries each one's step, `run [read]` and `run [land]` (`no change read of 1`), and observes nothing, while a batch of a branch alone whose read fails is read once a tick.
With each GitHub read's first try failing, each slot that reads a compare key reads the PR beside it on its retry, so the compare key's read spends none of the PR's retries; a tick of PRs and a compare key runs the steps `read` then `land`, and a tick with no compare key `read` alone, as before.
While every land read's `ls-remote` fails after 3 s (a `git` stub in the harness), a tick's `PR.observe` for the PR beside the compare key is sent before its `land` step's third try.
A tick that reads a compare key and promotes a branch to its PR sends `Branch.promote` before its `land` step runs, as its journal orders them: `test_a_branchs_promotion_goes_before_the_land_step_of_its_tick`.
Skipped without `restate-server` on PATH.
