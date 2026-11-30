`tests/test_durable_cutover.py`: the producers end to end through `tests/durable_harness.py` with a stub `gh` (the poller test's fixtures),
the harness's stub `reason-network` and the package's `ledger`: a real `git push` to a `github.com/` bare remote fed to `cos/bin/claim.py` subscribing the branch with the session's `person`,
`pane` (`REX_BLOCK`) and real `cwd`,
the poller promoting it and the PR waking the pusher with the exact packet through `me/cos-actions` with that pane and cwd,
its entry's `owner` its conversation and its own `Owner` object holding the PR's wake,
the hook rerun with the same idempotency key creating no invocation and changing nothing,
and the pusher's next push acking the pending wake;
`cos ack` on a wake delivered after `cos watch` clearing `pending`, keeping the owner and the reason in `acks`, a second `cos ack` exiting 1, and the poller's next reads sending nothing;
`cos watch` and `cos unwatch` (this session first,
a second session behind it,
`--take` back and forth three times each landing,
a repeat changing nothing,
a declined session refused,
`--take`,
an unwatch after a take declining again,
everyone declined outside a session,
a pushed branch's subscriber declined outside a session before the poller promotes it and promoted declined with no send,
no send for a healthy PR);
a closed PR leaving the poller once its owner is told, and its reopening waking the owner again once the owner runs `cos watch`.
Skipped without `restate-server` on PATH.
With its own harness (`COS_DELIVER_S=5`, one poll an hour),
on macOS: a wake whose host never replies leaves `Owner.offer` running on its deliver wait,
and `cos install-launchd --refresh` as the orchestrator,
with a stub `launchctl`,
waits for it: the stub's `kickstart`,
the restart,
reads the offer `completed`,
and the refresh prints `Waited <n> s`.
