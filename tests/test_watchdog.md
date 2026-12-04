`tests/test_watchdog.py`: `cos watchdog` (`cos/bin/watchdog.py`) with the package's `ledger`,
stub `rex`,
`rex-agents` and `reason-network`,
a Claude Code registry and transcripts in a temp config,
a Codex chief in `chief.json` naming the test's own process,
a local HTTP server standing in for restate-server's ingress alone (`PR.get` answers each PR's state, and the admin API is a closed port, as on every machine but the orchestrator),
and the clock patched,
so nothing real runs.
Each class at its threshold and nothing below it: a Claude Code lead idle 4 minutes (counted from its last transcript write too) is nudged;
one waiting on a permission prompt 150 s goes to its chief, the prompt in the text;
one reading busy or shell with no status change, transcript or subagent write for 30 minutes goes to its chief with that evidence in the text;
a transcript or subagent write under 30 minutes keeps a busy lead out.
One incident per task and conversation: a second tick sends nothing again, and a new lead conversation gets its own nudge.
The 15-minute timer starts on confirmed delivery: delivered 14 minutes ago sends nothing, 15 goes to the next rung, and a delivered pop-up is the last word;
a `queued:` send is not delivery and the chief gets it in the same tick;
no Reason address for the lead or its chief sends the pop-up at once;
a failed pop-up is sent again the next tick, and only once it goes;
a lead whose Reason address cannot be read, or whose send fails, tells no one else and is tried again the next tick, its 15 minutes counted from the delivery;
a chief whose address cannot be read keeps the chief rung, with no pop-up, and so does a chief with one conversation unknown and another queued, until one is delivered.
Cleared on progress: after a nudge wakes the lead, its next idle spell goes to its chief, not the lead; a lead that keeps writing after its chief was told gets no pop-up.
Scope: an open ask from the lead suppresses it and another lead's does not;
so does an open item on its task or to it (its question the chief passed on, a decision not yet delivered, an ask to it), and another task's does not;
a task with a `pr`, a `wait_for`, or not `active` is out;
so is a lead that exited cleanly or has no pane;
a lead quiet 40 minutes in a `cos teammate ask` held by a process of its own is left alone, and `cos watchdog` prints `waiting on reviewer since <HH:MM>Z (queue 0)` for it, until the ask is an hour old, when its chief is told;
the ask killed, or another lead's, leaves the lead watched;
a wait is matched by the lead's name, not the task's (task `login` led by `a`: `a`'s ask silences it, an ask by a lead named `login` does not);
out of scope clears the incident, a task that ended drops its record, and a ledger that is gone drops its records;
an unreadable pane keeps its incident and decides nothing, and so does another session in the lead's pane (a `/clear`, a fresh `claude`);
a lead whose registry cannot be parsed is skipped with one line naming it, its record as it was, and the next lead in its ledger is still nudged.
A Claude Code lead on a `~/.claude-<name>` account no variable names is read from that dir's registry and transcript.
A Codex lead is read from its Rex pane: idle nudges it, blocked and a stale working pane go to its chief, and a child record's update is progress; a pane in error 150 s goes to its chief with the pane's message.
An open task with a PR: a PR object that does not list the task's lead (one never read, as when the lead's push went unseen) gets one `PR.subscribe` with `via: ledger`, the lead's address, worktree, this machine's person, its pane and its real cwd, and none once it is listed;
a lead listed declined or offline, a PR last read merged or closed, and an ended task get none.
A PR read open whose current wake is `missed` files one `orphan:<hash of the PR and wake key>` item to the driver and rings the chief, naming the PR, its flags, the wake key, the task, the lead's resume line and `cos watch <PR> --take`;
the same key, once rung or answered, is told no more, and a new missed key is told again, two keys on one head that share their first 128 characters included;
a missed wake the PR's last read has moved past files nothing, in its own record and in an earlier build's `missed` field.
While the lead's `cos teammate ask` is in flight, its missed wake files and rings nothing; once the ask is killed it is filed and rung.
A task with no lead (the chief's own, task `a`) is never silenced by the ask of lead `a` (of task `login`): `cos watchdog` prints the wait for `login` alone, and `a`'s missed wake is filed and rung.
A ring Reason fails is tried again each pass while its item is open, until one goes through, and not after the item is answered.
A PR read open with flags and a delivered wake, or ready to merge, whose lead has no live pane, goes to the chief the same way once per head, keyed by the read's wake key; with a live pane, no flags and not ready, or another active subscriber owning the PR, it does not.
A task with no lead (the chief's own, `ledger new` with no `--lead`, no pane) is no quiet lead, gets no subscribe (not even for a former lead's conversation rex-agents still records under its id), and its ready PR is no orphan;
its missed wake is filed and rung with no word of a lead: `Take the PR: cos watch <PR> --take.` With no admin API, a missed wake read through the ingress is filed and rung.
A `PR.get` that fails prints one line for its task and the next task's wake is still filed; a Restate that does not answer prints one line per PR task and the no-PR leads are still watched.
`cos watchdog` alone prints each lead's observation and what `--auto` would do, then what it told and when, and for a PR task the subscribe or the item for the chief it would send, and writes and sends nothing; bad usage is refused.
