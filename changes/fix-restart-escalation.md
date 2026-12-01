Stuck automation now says so instead of failing silently.
`cos restart-stale` reports a worker it cannot restart once per session,
installed version and kind of stall (status `shell` held an hour, 3 failed `/restart` tries with the last failure's why, or a Claude Code with no `/restart`) to the live chief of the ledger the worker's task is in,
else to you as a pop-up;
when neither is reached, the next pass tries again.
`cos teammate host`'s deliver still replies `failed` for a pane that runs a program with no live Reason session,
so the orchestrator's failover is unchanged,
but first puts the packet in the ledger inbox of the open task the session leads (`--to` its lead, keyed by the packet) and pops you up once a week per conversation to run `/mcp` in that pane and reconnect reason-network.
The deliver request and reply do not change.
`ledger remind` is gone: nothing sent a reminder once the `Ledger` tick went, and `board --json` no longer has a task's `reminders`; a log with old `remind` events still loads.
`cos serve` stamps `<state root>/.sweeps/<name>` when each of its doctor,
revive,
restart-stale and watchdog loops starts and after each pass,
with its deadline and the uptime on a clock that stops in sleep,
and `cos doctor` (and `--alert`) reports the loops late past their deadlines as one problem,
`cos serve` hung or down.
`make test` sets `REASON_NETWORK` to a path that does not exist, so a test that forgets its Reason stub never pops up the human.
`com.0xjgv.cos-doctor` is back as a launchd job on every machine, running `cos doctor --alert` every 15 minutes outside `cos serve`, since launchd restarts a `cos serve` that exits but leaves one that hangs; `cos serve` keeps its own doctor, and `.doctor-alerted.json` is now written under a lock.
`cos update` loads the job where a LaunchAgent can; on a machine with no screen login, as on the mini, an admin runs the commands `cos install-launchd` prints once more.
