`tests/test_chief.py`: `cos chief`'s launch (claude with its model and name, `cos.md` appended and the caller's arguments, the default ledger `cos-<repo dir>` under `XDG_STATE_HOME`, `LEDGER_AS=driver`, `COS_ROLE=chief`, no `COS_PROFILE` and no hooks in its settings),
and `cos chief` sending nothing to a stub ingress.
One chief per ledger, with Reason's `who` and Rex stubbed: a new chief gets a `--session-id` and is recorded in `<ledger>/chief.json`;
a second chief is refused while the recorded one is live (in its pane, only in Reason, or started outside Rex under a minute ago), naming its Reason address, Rex session and pane and its resume line;
a dead recorded chief does not block, nor one recorded in the caller's own pane, nor a malformed record, and its resume is offered;
unreadable liveness refuses without naming the override;
`--resume` of the recorded chief starts, `--resume`, `-r`, `--resume=` of another conversation is refused while it lives, and `--continue`, `-c` and a bare `--resume` always;
`-p` and `--help` neither check nor record;
`--fork-session` gets its own `--session-id`;
and `COS_CHIEF_FORCE=1` starts a second chief, leaving the live one's record, or records itself when none lives.
