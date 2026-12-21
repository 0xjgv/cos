`tests/test_watchdog.py`: `cos watchdog` (`cos/bin/watchdog.py`) with the package's `ledger` behind a stub that logs each call and fails `show` or `rung` on demand,
stub `rex`,
`rex-agents` and `reason-network` (which logs each verb and can take a second per send),
`gh` and `claude` stubs that log each call and fail,
the lead's transcript in a temp config,
a Codex chief in `chief.json` naming the test's own process,
the test's own `wakes.db` under its scratch state root,
its PR docs written per test,
and the clock patched,
so nothing real runs.
An open task with a PR: a PR doc that does not list the task's lead (one never read, as when the lead's push went unseen) gets one entry through `wakes.subscribe` with `via: ledger`,
the lead's address,
worktree,
its pane and its real cwd,
and `due` 0 so the loop reads it at its next pass,
and none once it is listed;
a lead whose push is on the doc of the PR's branch (the one last read, else the task's) gets none, no line and no `orphan:` item, and the next wakes pass puts it on the PR with `via: push`;
one still there after `WAIT_S` (two reads) is subscribed with `via: ledger`, and so at once is one whose branch's doc holds another conversation's push, or whose own push is on another branch;
a lead listed declined or offline, a PR last read merged or closed, an ended task and a task whose `pr` is a change's compare key (nothing reads one yet) get none, each doc left as it was and no row written for the last.
A PR read open with `missed` files one `orphan:<hash of the PR and wake key>` item to the driver and rings the chief, naming the PR, its flags, the wake key, the task, the lead's resume line and `cos watch <url> --take`;
the same key, once rung or answered, is told no more, and a new missed key is told again, two keys on one head that share their first 128 characters included.
While the lead's `cos teammate ask` is in flight, its missed wake files and rings nothing; once the ask is killed it is filed and rung.
A task with no lead (the chief's own, task `a`) is never silenced by the ask of lead `a` (of task `login`): `cos watchdog` prints the item it would file for `a`, and `a`'s missed wake is filed and rung.
A ring Reason fails is tried again each pass while its item is open, until one goes through, and not after the item is answered.
A chief with two conversations, one whose Reason address cannot be read and one whose send is only queued, is unknown, not unreachable: the item is filed once and its ring left untold, and the next pass's delivered ring marks it told with no second item.
A PR read open with flags and a delivered wake whose lead has no live pane goes to the chief the same way once per head, keyed by the read's wake key; with a live pane, no flags, or another active subscriber owning the PR, it does not.
A PR read open with no flags and ready to merge whose lead has no live pane files and rings nothing, while the same read with `conflict` and not ready files one item and rings the chief.
Under a `cos set` rule, a kind it drops files and rings nothing, the kinds left are filed alone under their own wake key, and the rule's end files the missed wake whole.
A paused PR still gets its lead subscribed but files and rings nothing, in a dry run names nothing, and goes to the chief once after the pause; a pause set while the ledger is read files and rings nothing.
A missed wake on offer to a session files and rings nothing until that offer ends, then files one item and rings the chief.
A missed `conflict` wake of an older head files and rings nothing once the PR reads ready to merge with no flags, and files one item and rings the chief beside a read that holds no `ready` field; one of a kind the last read, which shows another, no longer shows files and rings nothing.
A task with no lead (the chief's own, `ledger new` with no `--lead`, no pane) gets no subscribe (not even for a former lead's conversation rex-agents still records under its id), and its ready PR is no orphan;
its missed wake is filed and rung with no word of a lead: `Take it: cos watch <url> --take.` A subscribe that fails (another writer holding `wakes.db`'s write lock past its 5 s) prints one line for its task, naming `database is locked`, and the next task's wake is still filed;
a `wakes.db` that cannot be read (bytes that are not SQLite) prints one line for the ledger's PR tasks, naming the file and the cause, and a task with no PR gets nothing.
`cos watchdog` alone prints, for a PR task, the subscribe or the item for the chief it would send, and writes nothing (`wakes.db` included) and sends nothing.
Pending rings,
with `cos tell` run from lead `a`'s shell: a tell,
or a `cos flag`,
filed while cos-x's chief,
a Claude Code one in the test's own process,
has no Reason address for the conversation its registry names,
its conversation before its `/clear` (`chief.json`'s `previous`) and cos-y's chief live at addresses of their own,
prints `no live chief reached` with the retry line,
and two passes print `no live chief reached, rung again next pass`,
send nothing and leave its ring `pending`;
once its conversation comes online at an address of its own, the next pass prints `cos-x: inbox #3: rang its chief`, sends it once, to that address, with its text and `(inbox #3)`, and its ring reads `rung`, and the pass after prints nothing;
a tell rung at once, or answered before a chief is reached, is never rung again, and `review_queue.ring_item` on an answered item says so with no send;
two `ring_item` processes on one item at once, each send taking a second, send it once;
a tell whose chief's Reason `who` fails prints `Reason failed` with the retry line, a pass prints `Reason failed, rung again next pass` and sends nothing, and the pass after Reason answers rings it;
a `ledger show` or `ledger rung` that fails prints its line with the cause (`show refused`, `rung refused`) and `rung again next pass`, and the next pass rings it again and marks it;
an item answered between its send and its `ledger rung` (refused `item_closed`) counts as rung and is not rung again;
a pass over open items with no ring pending (one rung, one filed with no ring, a pending one answered) calls `ledger` only for its board and inbox reads, and Reason, `gh` and `claude` not at all;
`cos watchdog` alone prints `cos-x: inbox #3: its ring is pending: would ring its chief` and sends nothing;
while another open file holds cos-x's `deliver.lock`, a pass prints `its ledger's deliver.lock is held, rung again next pass`, sends nothing and ends long before the lock's 15 s release, and the next pass rings it.
The record: a task that ended drops its `told` mark, a ledger that is gone drops its records, and a `watchdog.json` entry an older cos wrote for a quiet lead (`gen`, `nudged`, `incident`) loads, keeps its keys, takes the `told` mark, and its wake is rung once.
Bad usage is refused.
