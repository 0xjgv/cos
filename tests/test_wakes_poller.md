# test_wakes_poller.py

Covers the read side of `cos/bin/wakes.py`'s pass (`wakes.tick`): GitHub read as `cos serve`'s loop reads it, through `prstate.states`, `cos-gh` and a stub `gh` that answers its batched GraphQL from fixtures, and the pass killed mid-wake.
Each class keeps the class and method names of the `tests/test_durable_poller.py` case it ports, so one rule reads the same in both files.

- `PollerTests`: each due PR read once a pass and stored as `prstate.derive` makes it from `github_facts` with the viewer,
  a pass whose every read fails (it changes no doc but each PR's next read, promotes no branch, runs no duty of a read, and says so on stderr),
  a branch promoted to the PR at its push,
  the new PR on a reused branch,
  a merged PR at its push,
  a branch pruned a week after its last push,
  an ended PR read no more until a push or a subscribe brings it back,
  and a PR of another repo whose head is the branch left unpromoted.
- `CadenceTests`: the hot delay (60 s) for a running check, a fresh head, a fresh push or a wake held to settle, and the cold one for the rest.
- `BaseTests`: a conflict wakes once per base head, a base that moves under a failed check wakes nobody, and a check GitHub never started wakes nobody while a real failure beside it does.
- `CrashTests`: a pass killed by a `BaseException`,
  as a kill ends it,
  between a wake's send and its record (the next pass sends it once more and records it),
  after the offer is written and before the send (the next pass sends it with no new read),
  and while the read's packet is built (the next tick reads it again and sends it).
