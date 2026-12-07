`tests/test_durable_pr.py`: `PR.observe`,
`timeout`,
`session`,
`prune` and `ack`,
and `Owner.stop`,
through `tests/durable_harness.py` with its stub `reason-network` (`who` per conversation,
and each machine's `cos teammate host` answering `deliver` from per-conversation files: a live session on that machine sent the packet,
a resumable gone one `resumed`,
a forced `failed`,
`unknown` or no reply),
driven by fabricated PR states,
each step waited on through the journal of every invocation it set going (`Harness.wait_undelayed`),
since a wake is an `Owner.offer` answered by `PR.report`,
and a 1 s ack timer only in the cases that wait for one: one send to the first subscriber with the next address named,
then the `cos ack` line (under 25 words) and `cos unwatch` last,
a repeated `wake_key` sending nothing,
a new one going to the same owner,
a failed send marking the subscriber `offline` (`deliver failed`) and the second getting it one report later,
a failed `who` read on the session's machine changing nothing,
`PR.observe` deriving from the facts it is sent (`pr_facts`, which a state with the flags each test names derives from) and its last read what a live read derives from the same facts and last read (flags, `ready`, `next`, `wake_key` and a head's no-checks wait past its grace kept),
the last read's `flags_since` kept across reads of one flagged head,
new at a new head and gone with the flags,
no ack failing over to the next subscriber (`no ack`),
a `no ack` subscriber not offered that wake again and offered the next wake key,
its push of another head through its branch (`branch: true`) once the wake went missed answering it (no second packet, `missed` gone, the pusher active and the owner left as it was, the next read of that head waking it),
also while an offer of another key waits on its report,
and retiring an offer of that same wake to another subscriber so its failed report hands it to nobody,
a push from a subscriber the missed wake never went to,
of the wake's own head,
or one `Branch.promote` carries (no `branch`),
getting the missed packet,
the owner's push stopping that,
another subscriber's push and a stale push not,
a `via: ledger` subscribe (`cos watchdog`'s) changing nothing for a conversation the PR lists and adding one it does not,
a failed `who` during failover holding `pending` at the candidate tried with `phase: retry` and its retry timer delivering it,
facts with no `checks`,
facts `derive` raises on and an earlier build's `{s, cycle}` failing terminally with no `last` written,
and the next good read observed,
a declined owner staying declined when its timeout fires,
nobody left setting `missed` with one pop-up per head listing the resume lines,
a session its machine can neither reach nor resume marked `deliver failed`,
the first subscriber back getting the missed packet,
a subscriber seen live staying `offline` while the owner takes the wake,
and revived when a walk reaches it,
a late report for an older offer (another gen, owner or key, or one already delivered) changing nothing and a failed one with no reason refused,
a session `Owner` holding two PRs keeping each PR's wake,
CI round and re-requests apart and each `prune` retiring only its own entry (`Owner.retire`),
the last leaving it no state,
a session packet's `round <k>` line from 2 (no chief told at 3) and a green read starting the rounds over,
an earlier build's state (entries with no `owner`, a `pending` with no `phase` and its scheduled ack timer, the PR's `popped` and `rerequested` marks) read as before,
the marks moved to the duty `Owner` and the entries rewritten by the next write,
a merged or closed PR telling each non-declined subscriber once through its `Owner` (a notice its machine replied `unknown` to or never answered retried for that subscriber only, the PR leaving the poller once every one is told and a `prune` scheduled),
`prune` clearing only an ended PR,
at its own end (one scheduled for an earlier end leaves it),
and leaving a live PR in the poller,
a late end report after the PR reopened ending nothing (no `ended`, `told`, `telling` or prune),
a `--take` while another session's offer waits on its report offering the wake again so the late report changes nothing,
a reopened PR waking again for the same state,
a PR turning healthy before the timeout not failing over,
a reviewer past the head re-requested by the duty `Owner` in one `gh` call once per (sha, reviewer),
its marks in that `Owner`'s `prs`,
a failed re-request one pop-up and no retry at that head,
and an end notice to a gone session resuming nothing (`resume: false`, `fyi` the PR on every end notice's request) and given up at its `failed` reply;
an acked wake keeping its session active and the owner, its key in `delivered` and no pop-up when the ack timer fires, where the same wake unacked goes `no ack` with the `no subscriber can take it` pop-up, the acked state then waking nothing and a new head waking the session again;
`PR.ack`: another subscriber,
a stranger,
a declined session and a wake still `offered` answered `acked: false` with the state unchanged,
a `pending` with no `phase` acked,
one idempotency key one `acks` row and a later call `acked: false`,
`ask` popping the human up once with the question,
the session's address and its resume line (`popped` true),
a failed pop-up `popped` false with the ack kept,
a late ack after `no ack` and its pop-up making the session active and the owner again with `missed` gone and its `acks` row `late: true`,
the same state then waking nothing and a new key delivered to it,
a late `ask` popping the human up,
a late ack from a conversation that never held the missed key,
a stranger,
a declined session or with nothing missed answered `acked: false` with the state unchanged,
and bad input (a bad `conv`, a blank or non-string reason, a non-bool `ask`, a missing or extra key) failing terminally with nothing written;
`Owner.stop` with `machine.json`'s `stop_gate` at `block`: a delivered,
unanswered wake owed once with the two-line reason naming the PR and its flags (a push older than the offer not answering it, no line matching `actions.WAKE`, the packet not repeated),
nothing on a second stop (and `cos claim-hook --harness claude-code` run twice at once on one Stop, as a Claude chief whose own settings carry the hook does, refusing it once with one `stops.jsonl` row; the same pair on a resume printing the missed wake once),
owed again for a new key;
with the hook's `{seen}`, a wake owed at each stop until `seen` holds its PR and key (the same key on another PR does not), so one a hook gave up on is owed again;
nothing owed after an acking push, a healthy read, a read moved past the wake, a `cos ack` (the next wake owed again), `cos unwatch`, or a push made while the wake was offered;
another session's take owed by that session alone;
a wake still `offered` not owed and a `pending` with no `phase` owed;
two PRs in one reply;
and with no `machine.json`, no `stop_gate`, `off`, `block`, then `off` again, the owed wake recorded once per key each time, its reason only at `block`, read at each stop;
with a 60 s ack,
`PR.session`: an ending owner going `offline` (`session ended`) and its pending wake offered to the next subscriber at once,
with its old timer then ignored,
an ending owner with nothing pending giving up the PR,
an ending non-owner leaving the owner its wake,
a repeated end changing nothing,
a resume taking a missed wake with no Reason send (owner, delivered, recorded in its `Owner`, a scheduled timer that applies while the earlier one does not),
a resume of the owner holding a delivered wake unacked,
which died with it,
printing that wake again with no Reason send (a new `gen` and timer, the earlier timer then doing nothing, the same start's second hook printing nothing, and the ack answering it),
through the real `cos claim-hook`: the sole subscriber's unclean `SessionEnd` (reason `other`) leaving its PR as it was with no pop-up and its resume printing the wake again,
where a clean one (`prompt_input_exit`) takes it `offline` (`session ended`) with the wake missed and one pop-up,
a resume leaving a live owner its PR (one that took it while the wake was missed included),
an ended session seen live at the next wake revived,
a declined subscriber's end and resume changing nothing,
a resume recording its new `person`,
`pane` and `cwd` so the next `deliver` names them,
a malformed call (a bad `conv`, any `owner`, a `conv` with `delivered` and `key`, `pane` with `live: false`, a non-string `person`) failing terminally,
and an earlier build's lead entries (the lead's push-made one read as its conversation's, its ledger's binding with no conversation dropped) and the offer its lead `Owner` held made again to that conversation,
delivered,
and taken offline by its `SessionEnd`;
`deliver` with a 2 s reply wait: a live session's wake sent to `me/cos-actions` (no `--from`) as `{id, conv, pane, cwd, packet, resume: true, reply}` and delivered there,
the stub host resolving the `reply` awakeable,
the `Owner` keeping the reply as `delivery` and a later read past the wait sending nothing again;
a gone one `resumed`, owning the wake with no Reason send, its resume's hook printing nothing more;
`failed` going to the next candidate;
`unknown`, no reply and a reply naming another id or no JSON holding the wake (no owner, pending or missed) and the next read offering it again with a new `id` and awakeable;
a session on another machine is `tests/test_durable_two_machines.py`'s, against that machine's real host, but for an earlier build's entry with no `person`, woken through its address's machine, and told there when its PR merges;
with `COS_POLL_S` at an hour,
so no tick carries a push,
a promoted Branch: the owner's next push reaching `PR.subscribe` at once and acking its wake (no failover at the ack timeout),
a push forwarded to its still-open PR also staying on the Branch,
back in the poller,
for the next PR's promote,
a push after its PR ended staying on the Branch,
back in the poller,
for the next PR's promote,
and `Branch.prune` clearing a promoted branch a week after its last push;
all of that with `COS_SETTLE_MAX_MIN=0`,
then at 6 s: a burst across two reads (a thread, then a comment, on one head) sending one WAKE that names both,
a failed check with another still running held until it finishes and the packet naming every failure,
a hung check held until the cap,
a conflict alone sent at once,
a new key held to settle retiring the pending wake so its ack timer fails nobody over,
and the read after a failed send due at once (the settle kept until delivery).
Then with `COS_POLL_S` at an hour, so `COS_POLL_HOT_S`, the backoff base, is 60 s: an unreachable subscriber offered a wake once over five reads, again only once its backoff is due, then at 120 s, and at the hour cap, the human popped up once;
an unread subscriber's wake waiting for it rather than skipping to the next;
the backoff reset by the session's live hook, its push, its ack, and a new wake key (a healthy read clearing it, and a key back after another starting over);
a failed target still backed off passed over for one back live and in a handoff;
a failed pop-up tried again at the next read with no offer;
a failover reaching an unread target still backed off;
2000 misses staying at the cap;
with a 1 s ack timer, a backed-off subscriber leaving the failover and its pop-up on time.
`prstate.wake_due` on a fixed clock runs without `restate-server`: a new key held for one confirming read, another key held for its own confirming read on the first key's 10-minute clock, a pending check or rollup holding a seen key until 10 minutes, a conflict alone due at once.
The rest is skipped without `restate-server` on PATH.
