`tests/test_deliver.py`: `cos teammate host`'s deliver action (`cos/bin/deliver.py`) through `teammate.actions`,
its `cos-actions` listener,
against stub `rex`,
`rex-agents`,
`ledger`,
`claude` and `reason-network` reading one world file: each liveness row (a pane running a program,
found through `session inspect` and read scoped to its session,
with a live Reason session `delivered` with one send to its address looked up as its own conversation,
and failed with no Reason session or a failed send;
the pane's session off Reason sent nothing,
its packet one `ledger ask <task> ... --to <lead> --key wake:<conv>:<id>` on the open task it leads (`LEDGER_DIR` its ledger, no `LEDGER_AS`),
a new item for each request,
and one `reason-network send --notify` pop-up to this machine's person naming the conversation,
its ledger and task,
the pane and `/mcp`,
not sent again while kept;
a session leading no task, or only a done one, only the pop-up;
an unreadable ledger no item, said in the reply;
a failed pop-up not kept, so the next request sends it;
no pane,
or a bare shell with no status records,
and no Reason session resumed with `claude --resume <id> -- <packet>` in a new tab of the Rex session `cos-sessions` (the session made once, then a tab in it),
with `CLAUDE_CONFIG_DIR` for a transcript under `COS_LEAD_CONFIG` or a `~/.claude-<name>` directory holding `.claude.json`,
never one without it nor a copy such as `~/.claude-work.bak`,
`.old`,
`~` or `.2026-12-02`,
on the account holding its newest copy when `cos failover` left one in each (and on the default with none when that copy is the newest),
and none for one under `~/.claude` while `CLAUDE_CONFIG_DIR` is `~/.claude/`,
failed with no transcript or `resume: false`;
a live Reason session with no pane here `failed` (elsewhere);
Rex or Reason unread `unknown`, nothing done);
a lead with a rex-agents record resumed with `rex-agents resume --name <lead> --task <packet>` as its open ledger task's owner, a record no open task names failed and an unreadable board `unknown`, neither resumed plain;
a lead whose worker Rex restored as a husk (a bare shell still labelled with it, which the stub `rex-agents` refuses to resume over) has that pane closed (`rex block close -s <session> <block>`), then resumes in `<ledger>-leads`;
a lead whose worker runs in another pane is `unknown` with no resume, so is one another resume reopens between deliver's look and its own (`already has a Rex pane`, its pane running), while that refusal over a pane that runs nothing is `failed`;
a gone lead whose task's PR is merged or closed failed with `cos close <task>` in its reason and one whose PR cannot be read `unknown`, neither resumed, and one whose PR is open resumed;
a session that exited cleanly (its `.sessions/ended` record) is never resumed, and is once the record goes;
an unreadable ledger does not hide an open lead found in another;
a wake for one conversation never resumes another that the lead's name now maps to;
a lead known only by its task's `lead_conversation` (no rex-agents record) is never resumed plain: failed for a merged PR, a done task or an open one, which names `cos start --recover`;
each reply resolving the request's awakeable at a stub ingress and none sent over Reason;
a repeated id acting once and resolving the repeat's awakeable with its stored reply, an id cut short replying `unknown`;
a request with no awakeable `failed` with nothing done;
a crash while acting `unknown` at once;
a failed resolve one stderr line, the host going on;
a sender other than `machine.json`'s orchestrator person, or none named, refused with one stderr line and no reply;
a bad request `failed` with nothing done;
a close request (`close: <PR>`) running `cos close <task>` with `LEDGER_DIR` set to the ledger of the open task whose `pr` is that PR and whose lead is the request's conversation (by `lead_conversation` or its rex-agents record), and no `LEDGER_AS`;
a watcher, a todo task, a done or dropped one whose worktree is gone, or another PR closing nothing, `delivered`;
a done or dropped task whose worktree is still there `failed`, one `ledger ask - ... --to driver` naming how to reopen and close it;
an unreadable ledger skipped when a later one holds the task;
a Codex lead found by its rex-agents record closed like a Claude one;
the verified lead task found past an earlier ledger's same-named one;
a delivered or failed close given again for the same end without acting, a later end acting afresh;
a rex-agents worker of another ledger,
task or conversation (a relaunch),
or a live one whose record cannot be read,
or a lead that missed its end notice (`notice` missed or absent, or gone and live again in Reason, its Rex pane or its worker's current pane),
not closed and one item to the driver,
a still-gone one closed and an unreadable Reason `unknown`;
a gone session not resumed replying `gone: true`;
a request naming its `wake` (`{pr, key}`, no `ack_s`) typed into a live session once,
a repeat of its packet text within the ack delay (`COS_ACK_S`) replying `delivered` with no send,
a repeat to a new Reason session of the conversation (another `since`) or to another address typed,
changed packet text for the same wake,
or the same text for another wake key,
typed,
a repeat to a Reason session with no `since` typed each time,
and the same one typed again past the ack delay;
a wake carrying the orchestrator's `ack_s` typed again past that delay, not past this host's `COS_ACK_S`;
an `ack_s` of 0, or past a week (how long `deliveries.json` keeps a mark), typing each repeat;
a `wake` whose `ack_s` is a string, a negative number or a boolean `failed`;
a send Reason only queued (its `queued:` receipt) `failed`, naming the address, with nothing marked, so the next request types it;
a refused close `failed` with `cos close`'s stderr and one `ledger ask <task> ... --to driver --as heartbeat --json --key auto-close:<task>:<end>`, `unknown` when that item cannot be written, and its retry, the worktree clean by then, writing only the item;
an unreadable board with no task found `unknown`, and a close that is null or no PR URL `failed`, nothing run;
`cos teammate host` listening as `teammates` and `cos-actions` at once;
and `cos machine --write --orchestrator <person>`,
`--notify <person>`,
`--stop-gate block|off`,
`--auto-revive on|off`,
`--auto-restart on|off`,
`--auto-watchdog on|off`,
`--auto-failover on|off`,
`--auto-promises on|off`,
`--auto-canary on|off`,
`--auto-merge on|off`,
`--auto-chief-revive on|off` and `--merge-repos <owner>/<repo>,...|off` (the one value that may hold a `/`; none or a leading `-` refused) recorded with this machine's Reason person (each null until set),
each kept by a later `--write` that names only another,
bad usage (`--stop-gate` with no value, `on`, `BLOCK`, `--stop_gate`;
`--auto-revive` with no value, `block`, `1`, `--auto_revive`;
`--auto-restart OFF`;
`--auto-watchdog` with no value or `0`;
`--auto-failover no`;
`--auto-promises` with no value or `1`;
`--auto-canary` with no value or `1`;
`--auto-merge yes`;
`--auto-chief-revive` with no value or `yes`) refused with nothing changed;
and a write while Reason names no machine keeping the recorded identity;
a write that names a Corgea repo (owner or name corgea, in any case, beside another or not) refused, the human's too, with one stderr line naming it and nothing written;
a write that adds a repo to the merge list (in any case, or after `off`) refused inside an agent (`CLAUDECODE`) with one stderr line naming the repo and the reason and nothing written,
the other keys in the same write included,
while naming a listed repo again,
removing one and `off` go through for anyone and the human (no marker, the fixture `ps` showing a terminal) adds one.
A write holds the flock on `machine.lock` beside `machine.json` from its read to its replace, after its probe: one started while the test holds that lock waits past its probe, then lands once the lock is released.
An agent's shrink of the merge list (`a/x,b/y` to `a/x`) is judged against the file it replaces: with the human's `off` written during its probe (the stub `reason-network who` writes it) it is refused as adding `a/x`, and `off` stays.
With `LEDGER_DIR` a ledger linked into the state root from elsewhere, `cos machine` and `cos machine --write` read and write the state root's `machine.json`, the one `human.merge_repos` reads for that ledger, never the one beside the link's target.
`effects.ledgers()` then finds that state root and the link in it.
`transcript_home` skips a transcript the glob finds but stat does not (a dangling link) and returns the account whose copy exists.
