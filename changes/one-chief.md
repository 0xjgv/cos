`cos chief` enforces one chief per ledger.
It records the chief's conversation (a new chief gets a `--session-id`),
Rex pane and directory in `<ledger>/chief.json`,
under `<ledger>/chief.lock`,
and refuses a second chief while that one is live,
read as `cos teammate host` reads a session: Rex runs its pane,
or Reason has its conversation online.
A record with no pane counts as live for its first minute, before Reason lists the new session.
The refusal names the live chief's Reason address, Rex session and pane, and its `claude --resume <id>` line.
A chief that exited does not block, and the new one's start prints `cos chief --resume <id>` to reopen the old one; `cos chief --resume <id>` of the recorded chief is allowed.
`--continue` and a bare `--resume` are refused, since their conversation cannot be recorded; `-p` and `--help` pass through unchecked.
When Rex or Reason cannot be read it refuses.
`COS_CHIEF_FORCE=1` starts a chief anyway; forced past a live chief, the new one goes unrecorded.
