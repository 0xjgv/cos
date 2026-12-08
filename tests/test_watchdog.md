`tests/test_watchdog.py`: `cos watchdog` (`cos/bin/watchdog.py`) with the package's `ledger` behind a stub that logs each call and fails `show` on demand,
or `rung` a given number of times,
or takes 5 s for a verb first,
stub `rex`,
`rex-agents` and `reason-network` (which logs each verb, and fails or only queues a send whose address or text a file lists),
`gh` and `claude` stubs that log each call and fail,
the lead's transcript in a temp config,
a Codex chief in `chief.json` naming the test's own process,
or a Claude Code one whose registry entries in a temp config start now,
after their processes,
a local HTTP server standing in for restate-server's ingress alone (`PR.get` answers each PR's state, and the admin API is a closed port, as on every machine but the orchestrator),
and the clock patched,
so nothing real runs.
An open task with a PR: a PR object that does not list the task's lead (one never read, as when the lead's push went unseen) gets one `PR.subscribe` with `via: ledger`, the lead's address, worktree, this machine's person, its pane and its real cwd, and none once it is listed;
a lead listed declined or offline, a PR last read merged or closed, an ended task and a task whose `pr` is a change's compare key (nothing reads one yet) get none, and nothing is sent for the last.
A PR read open with `missed` files one `orphan:<hash of the PR and wake key>` item to the driver and rings the chief, naming the PR, its flags, the wake key, the task, the lead's resume line and `cos watch <PR> --take`;
the same key, once rung or answered, is told no more, and a new missed key is told again, two keys on one head that share their first 128 characters included.
While the lead's `cos teammate ask` is in flight, its missed wake files and rings nothing; once the ask is killed it is filed and rung.
A task with no lead (the chief's own, task `a`) is never silenced by the ask of lead `a` (of task `login`): `cos watchdog` prints the item it would file for `a`, and `a`'s missed wake is filed and rung.
A ring Reason fails is tried again each pass while its item is open, until one goes through, and not after the item is answered.
A chief with two conversations, a Claude Code one of two processes, one whose Reason address cannot be read and one whose send is only queued, is unknown, not unreachable: the item is filed once and its ring left untold, and the next pass's delivered ring marks it told with no second item.
A ring to a conversation the chief stops running while Reason looks it up (`chief.json` comes to name `chief-2`) is unknown: nothing is sent and its ring is left untold, and the next pass tells `chief-2` and marks it told;
so is one whose lookup finds no address for the conversation the chief then leaves, which would be unreachable, and so told, were the move not checked.
A chief whose one conversation's send Reason only queues is unreachable (`its chief not reached`): its ring is told and not sent again.
A PR read open with flags and a delivered wake, or ready to merge, whose lead has no live pane, goes to the chief the same way once per head, keyed by the read's wake key; with a live pane, no flags and not ready, or another active subscriber owning the PR, it does not.
A task with no lead (the chief's own, `ledger new` with no `--lead`, no pane) gets no subscribe (not even for a former lead's conversation rex-agents still records under its id), and its ready PR is no orphan;
its missed wake is filed and rung with no word of a lead: `Take the PR: cos watch <PR> --take.` With no admin API, a missed wake read through the ingress is filed and rung.
A `PR.get` that fails prints one line for its task and the next task's wake is still filed; a Restate that does not answer prints one line per PR task, and a task with no PR gets nothing.
`cos watchdog` alone prints, for a PR task, the subscribe or the item for the chief it would send, and writes and sends nothing.
Pending rings,
with `cos tell` run from lead `a`'s shell: a tell,
or a `cos flag`,
filed while cos-x's chief,
a Claude Code one in the test's own process,
has no Reason address for the conversation its registry names,
its conversation before its `/clear` (`chief.json`'s `previous`) and cos-y's Codex chief live at addresses of their own,
prints `no live chief reached` with the retry line,
and two passes print `no live chief reached, rung again next pass`,
send nothing and leave its ring `pending`;
once its conversation comes online at an address of its own, the next pass prints `cos-x: inbox #3: rang its chief`, sends it once, to that address, with its text and `(inbox #3)`, and its ring reads `rung`, and the pass after prints nothing;
a tell rung at once, or answered before a chief is reached, is never rung again, and `review_queue.ring_item` on an answered item returns `skipped` with no send;
a pass whose inbox read gives the item another text sends the text its `ledger show` under the lock gives;
two `ring_item` processes on one item at once, each send taking a second, send it once (`rung` and `skipped`);
a `ledger show` that fails, or a `ledger rung` that fails and fails again when run once more, prints its line with the cause (`show refused`, `rung refused`) and `rung again next pass`, and the next pass rings it again and marks it;
a `ledger rung` that fails once runs again, and the item reads `rung` after one send and two `rung` calls, with no failure line;
an item answered between its send and its `ledger rung` (refused `item_closed`) counts as rung and is not rung again;
an answer `cos decide` left undelivered (`ledger ask --key decision:r --ring`, from `human`) is never rung by the watchdog,
though its chief is live,
nor is one the pass's inbox read shows as lead `a`'s tell,
whose ring's read under the lock shows the human's `decision:r` item for lead `a`: it prints `not rung: it is an answer cos decide delivers to its asker`,
sends nothing and leaves its ring `pending`,
while a `cos flag --key decision:ship` filed while the chief is offline is rung by the first pass once it is reachable;
a pass over open items with no ring pending (one rung, one filed with no ring, a pending one answered) calls `ledger` only for its board and inbox reads, and Reason, `gh` and `claude` not at all;
`cos watchdog` alone prints `cos-x: inbox #3: its ring is pending: would ring its chief` and sends nothing;
three pending items with no live chief cost one Reason `who` in a pass,
which prints `no live chief reached, rung again next pass` for the first and `rung next pass, as #3 is` for the other two,
all three still pending,
and all three ring once the chief is back,
after which `ring_item` returns `its chief was rung with it already`;
while another open file holds cos-x's `deliver.lock`,
a pass prints `its ledger's deliver.lock is held, rung again next pass` for its first pending item and `rung next pass, as #3 is` for the next,
sends nothing for cos-x,
rings cos-y's pending item in the same pass at cos-y's own chief's address,
and ends long before the lock's 15 s release,
and the next pass rings both at cos-x's chief's;
a tell whose chief's Reason `who` fails prints `Reason could not be read, so its chief was not reached` with the retry line,
and with three such items a pass costs one `who`,
prints that line with `rung again next pass` for the first and `rung next pass, as #3 is` for the other two,
sends nothing,
and the pass after Reason answers rings all three;
a send of one item alone that Reason fails (exits nonzero) or only queues prints `Reason failed, so whether its chief got it is unknown` or `its chief went offline as it was rung (queued)` with `rung again next pass`, the next item still rings in that pass, and the next pass rings the first;
a chief that moves during the first item's lookup (`chief.json` comes to name `chief-2`, live at its own address) prints `its chief moved as it was rung, before any send` with `rung again next pass` for it and sends it nothing,
the next item rings `chief-2` in that pass,
and the next pass rings the first there;
a chief of two processes, one conversation's send of the first item only queued and the other's `who` failing, prints the queued line for that item, and the next item still rings in that pass;
a `ledger show` or `ledger rung` that hangs (the bound on a ring's ledger calls cut to half a second) is cut off and prints its failed line with the timeout as its cause, the item pending, and the next pass rings it;
a `ring_item` that raises prints `ring failed, rung again next pass` with its cause, and the next item still rings;
a pass whose `rex-agents status --all` fails prints `cos watchdog: rex-agents status --all failed` and exits 1,
`cos watchdog` alone printing that it would ring a pending item and `--auto` ringing it,
each reading the ledger's inbox alone (no board read) and leaving `watchdog.json`,
which holds an entry a full pass would prune,
as it was;
in such a pass a ledger whose inbox read raises prints `cos watchdog's rings failed` with its cause, and the next ledger's pending item still rings, at that ledger's own chief's address.
An entry of the state root gone between the scan's `is_dir` and its next read of it holds up no ledger: the pass rings cos-x's pending item.
With cos-x a link to the ledger at `disk/a`, retargeted to `disk/b`, which holds a pending `#3` of its own, right after the ring's send, the pass prints `rang its chief`, marks `disk/a`'s `#3` rung and leaves `disk/b`'s pending.
The record: a task that ended drops its `told` mark, a ledger that is gone drops its records, and a `watchdog.json` entry an older cos wrote for a quiet lead (`gen`, `nudged`, `incident`) loads, keeps its keys, takes the `told` mark, and its wake is rung once.
Bad usage is refused.
