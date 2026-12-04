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
an answered key read again kept as the newest of the 20 `wakes`,
so a newer key evicts another and its return sends nothing,
an earlier build's 21 delivered keys trimmed to 20 but the last read's,
a new one going to the same owner,
a failed send marking the subscriber `offline` (`deliver failed`) and the second getting it one report later,
a failed `who` read on the session's machine changing nothing,
the last read's `flags_since` kept across reads of one flagged head,
new at a new head and gone with the flags,
no ack failing over to the next subscriber (`no ack`),
a `no ack` subscriber not offered that wake again and offered the next wake key,
a missed wake one subscriber read and timed out on offered at the next read to another whose failed delivery's backoff ran out,
the human popped up once,
its push of another head once the wake went missed answering it (no second packet, the record `answered` by `push` with the pushed sha, the pusher active and the owner, the next read of that head waking it),
answering with it an offer of another key still on its way to it,
and an offer of that same wake to another subscriber,
so its failed report hands it to nobody,
a push from a subscriber the missed wake never went to,
or of the wake's own head,
getting the missed packet,
the owner's push answering its wake,
another subscriber's push and a push older than the offer not,
a `via: ledger` subscribe (`cos watchdog`'s) changing nothing for a conversation the PR lists and adding one it does not,
a failed `who` during failover holding the wake at the candidate tried in phase `retry` and its retry timer delivering it,
a malformed `wake_key` failing terminally,
a declined owner's wake handed to the next at once,
the owner staying declined when its timeout fires,
nobody left making the wake `missed` with one pop-up per wake key listing the resume lines,
a session its machine can neither reach nor resume marked `deliver failed`,
the first subscriber back getting the missed packet,
a subscriber seen live staying `offline` while the owner takes the wake,
and revived when a walk reaches it,
a late report for an older offer (another gen, owner or key, or one already delivered) changing nothing and a failed one with no reason refused,
a delivered report of an offer another session took since letting its session ack the wake while the taker keeps it,
a decline handing the wake its session holds to the next at once,
a session `Owner` holding two PRs keeping each PR's wake,
CI round and re-requests apart and each `prune` retiring only its own entry (`Owner.retire`),
the last leaving it no state,
a session packet's `round <k>` line from 2 (no chief told at 3) and a green read starting the rounds over,
an earlier build's state (entries with no `owner`, a `pending` with no `phase`, its `delivered` and `wake`, the PR's `popped` and `rerequested` marks) read as before,
the old wake fields built into `wakes` and cleared,
by a `decline` too,
the pending wake offered once more at the next read and an ack timer given the whole pending matching nothing,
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
and an end notice to a gone session resuming nothing (`resume: false`) and given up at its `failed` reply;
an acked wake keeping its session active and the owner, its record `answered` by `ack` and no pop-up when the ack timer fires, where the same wake unacked goes `no ack` with the `no subscriber can take it` pop-up, the acked state then waking nothing and a new head waking the session again;
`PR.ack`: another subscriber,
a stranger,
a declined session and a wake offered but not yet read answered `acked: false` with the state unchanged,
one idempotency key one `acks` row and a later call `acked: false`,
`ask` popping the human up once with the question,
the session's address and its resume line (`popped` true),
a failed pop-up `popped` false with the ack kept,
a late ack after `no ack` and its pop-up making the session active and the owner again with the wake answered and its `acks` row `late: true`,
the same state then waking nothing and a new key reaching it,
a late `ask` popping the human up,
a late ack from a conversation the missed key never reached,
a stranger,
a declined session or with nothing missed answered `acked: false` with the state unchanged,
and bad input (a bad `conv`, a blank or non-string reason, a non-bool `ask`, a missing or extra key) failing terminally with nothing written;
`Owner.stop` with `machine.json`'s `stop_gate` at `block`: a held,
unanswered wake owed once with the two-line reason naming the PR and its flags (a push older than the offer not answering it, no line matching `actions.WAKE`, the packet not repeated),
nothing on a second stop (and `cos claim-hook --harness claude-code` run twice at once on one Stop, as a Claude chief whose own settings carry the hook does, refusing it once with one `stops.jsonl` row; the same pair on a resume printing the missed wake once),
owed again for a new key;
with the hook's `{seen}`, a wake owed at each stop until `seen` holds its PR and key (the same key on another PR does not), so one a hook gave up on is owed again;
nothing owed after an answering push, a healthy read, a `cos ack` (the next wake owed again), `cos unwatch` (the wake handed on, here to nobody), or a push made while the wake was offered, which answers it;
a read moved past a wake owing only the unanswered key it came back to;
another session's take owed by that session alone;
a wake still `offered` not owed;
two PRs in one reply;
and with no `machine.json`, no `stop_gate`, `off`, `block`, then `off` again, the owed wake recorded once per key each time, its reason only at `block`, read at each stop;
with a 60 s ack,
`PR.session`: an ending owner going `offline` (`session ended`) and the wake it held offered to the next subscriber at once,
with its old timer then ignored,
an ending owner whose push answered its wake giving up the PR,
an ending non-owner leaving the owner its wake,
a wake its holder exited with staying missed at the next read,
not offered back to it,
a repeated end changing nothing,
a wake back after a read with no flags going again to the session that read it,
a resume taking a missed wake with no Reason send (owner, held, recorded in its `Owner`, a scheduled timer that applies while the earlier one does not),
a resume of the owner holding a wake unacked,
which died with it,
printing that wake again with no Reason send (a new `gen` and timer, the earlier timer then doing nothing, the same start's second hook printing nothing, and the ack answering it),
through the real `cos claim-hook`: the sole subscriber's unclean `SessionEnd` (reason `other`) leaving its PR as it was with no pop-up and its resume printing the wake again,
where a clean one (`prompt_input_exit`) takes it `offline` (`session ended`) with the wake missed and one pop-up,
a resume leaving a live owner its PR (one that took it while the wake was missed, its unread offer leaving the wake `stale`, included),
an ended session seen live at the next wake revived,
a declined subscriber's end and resume changing nothing,
a resume recording its new `person`,
`pane` and `cwd` so the next `deliver` names them,
a malformed call (a bad `conv`, any `owner`, a `conv` with `delivered` and `key`, `pane` with `live: false`, a non-string `person`) failing terminally,
and an earlier build's lead entries (the lead's push-made one read as its conversation's, its ledger's binding with no conversation dropped) and the offer its lead `Owner` held made again to that conversation with a packet built from the read,
delivered,
and taken offline by its `SessionEnd`;
`deliver` with a 2 s reply wait: a live session's wake sent to `me/cos-actions` (no `--from`) as `{id, conv, pane, cwd, packet, resume: true, reply, wake: {pr, key, ack_s}}` and delivered there,
the stub host resolving the `reply` awakeable,
the `Owner` keeping the reply as `delivery` and a later read past the wait sending nothing again;
a gone one `resumed`, owning the wake with no Reason send, its resume's hook printing nothing more;
`failed` going to the next candidate;
`unknown`, no reply and a reply naming another id or no JSON holding the wake (no owner, the wake `stale`) and the next read offering it again with a new `id` and awakeable, to the subscriber that missed it fewer times;
a session on another machine is `tests/test_durable_two_machines.py`'s, against that machine's real host, but for an earlier build's entry with no `person`, woken through its address's machine, and told there when its PR merges;
with `COS_POLL_S` at an hour,
so no tick carries a push,
a promoted Branch: the owner's next push reaching `PR.subscribe` at once and answering its wake (no failover at the ack timeout),
a push `Branch.promote` carries answering a missed wake (by its session, at its sha) only when made after the offer,
else the missed wake offered to it,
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
a new key held to settle retiring the held wake so its ack timer fails nobody over,
a key back after a green read held to settle again while a check runs,
then sent with the packet of its own read,
and the read after a failed send due at once (the settle kept until delivery).
Then with `COS_POLL_S` at an hour, so `COS_POLL_HOT_S`, the backoff base, is 60 s: an unreachable subscriber offered a wake once over five reads, again only once its backoff is due, then at 120 s, and at the hour cap, the human popped up once;
an unread subscriber's wake held for the next read, which skips it while backed off for the next subscriber, and held when it is the only one;
a reader inside its ack delay but backed off from its wake not offered it first when the key comes back;
the backoff reset by the session's live hook, its push and its ack, a new wake key offered at once with each key keeping its own backoff, and a key back after another offered again only once its own is due;
a failed target still backed off passed over for one back live and in a handoff;
a failed pop-up tried again at the next read with no offer;
a failover reaching an unread target still backed off;
2000 misses staying at the cap;
with a 1 s ack timer, a backed-off subscriber leaving the failover and its pop-up on time, and a retry timer skipping the unread target it backed off for the next subscriber.
With a 1 s ack timer, each wake key's record in `wakes`: an unread wake whose session pushed another head after the offer not offered again;
a push answering a missed wake making the pusher the owner;
a push answering an older wake leaving the PR to the session holding the current one, whose stop gate and resume still find it;
a push from before the offer answering nothing;
an offer queued before its wake was answered not delivered by `Owner.offer`;
and a `--take` from a session already active getting the missed wake.
With a 3 s ack timer: a read moved past a held wake leaving its timer nothing to hand on;
a missed conflict still waking after a read that could not tell mergeable;
a wake read again after a read moved past it failing over once its first ack delay is up;
a wake whose key keeps coming back still failing over at its ack delay;
a session back live while its missed wake was not current getting it when its key comes back;
a session back live while its wake was away offered it afresh when it comes back, though its first ack delay ran out;
a take of a missed wake its session read starting a new ack delay rather than timing out at once;
and the session a wake reached acking it while its failover waits on another.
`prstate.wake_due` on a fixed clock runs without `restate-server`: a new key held for one confirming read, another key held for its own confirming read on the first key's 10-minute clock, a pending check or rollup holding a seen key until 10 minutes, a conflict alone due at once.
The rest is skipped without `restate-server` on PATH.
