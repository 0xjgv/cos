`cos watchdog --auto`, which `cos serve` runs each minute on every machine, chases a lead with no PR that has gone quiet.
A lead idle 4 minutes gets one nudge.
Its chief is told of a lead waiting on a prompt or with its Rex pane in error 150 seconds, or busy with no status change, transcript or subagent write for `COS_HUNG_MIN` minutes (30).
Fifteen minutes with no progress after a confirmed delivery passes it to the next rung: the chief, then you as a pop-up.
A Reason send counts as delivered only when it is not `queued:` for an offline session; when Reason cannot be read or its send fails, the same rung is tried again the next minute.
`cos machine --write --auto-watchdog off` or `COS_AUTO_WATCHDOG=0` switches it off, `cos doctor` says whether it runs, and `cos watchdog` alone prints what `--auto` would do.
`cos board` lists a lead with no PR whose pane is idle, hung or in error under a new leads stuck group.
