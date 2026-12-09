# test_wakes_subscribe.py

Covers the subscriptions `cos/bin/wakes.py` writes for a hook or the CLI, and the keys a pass reads from them.
`SubscribeTests` keeps the method names of the `tests/test_durable.py` `DurableTests` cases it ports, so one rule reads the same in both files.

- `SubscribeTests`: the harness reaching nothing real (a call that falls back to `wakes.Effects` fails, and `cos-gh` runs a `gh` that does not exist),
  one active entry per conversation stamped `since`,
  a repeated subscribe changing nothing and a blank worktree keeping the old,
  a take moving its session first and making it owner,
  a decline that lasts until a take,
  everyone's decline and a stranger's,
  the newest push kept,
  bad keys and entries raising `ValueError` with nothing written,
  a branch counting each push once per session,
  and one read per pass of each PR and branch due,
  an ended PR read no more.
