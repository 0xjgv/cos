`python3.13 -m unittest tests.test_wake_ctx`: `PR` handlers and `Owner.offer` run on an in-memory Restate context at the times each step names, no `restate-server`, under the harness's Python (uv when this one lacks `restate-sdk`, skipped with neither), with a stub packet builder and pop-up;
a step may name a tick, the time each `ctx.time()` adds as the handler runs.
`objects.load` rebuilding an earlier build's fields: at every point it awaits, a shared read of the state (`PR.get`) projects the same records, and the old fields are gone at the end;
an earlier build's `pending` of a key the last read had moved past offered again once a read comes back to that key and settles;
`PR.decide`, a ledger subscribe of a listed session and `PR.prune` building `wakes` from the old fields too, and a closed read of an ended PR and an end notice's `PR.report` leaving none of them;
an earlier build's PR closed with its key's settle due settling that key anew once it reopens, and one whose one end notice reported unknown after the upgrade, which leaves no `told`, `telling` or `ended`, offering the key the earlier build delivered again once it reopens.
`PR.report`'s first `delivered` at a fractional time arms the ack timer for the whole ack delay (`COS_ACK_S` 0.5), not less, and a `delivered` that reports after the deadline of a session offered its wake again inside its ack delay keeps that deadline, its timer due at once;
so does a read that picks a reader inside its ack delay while the clock runs past it before the offer;
a `--take` of a missed wake its session read letting that session ack while the new delivery is out, and the delivery starting a new ack delay.
A due key that an answered key's read came between settles again before it goes, and so does a key still settling when an answered key's read came between, and a key read again after the PR closed and reopened;
a key back after a read with no flags, its checks still running, not handed out by a `--take` and offered to the taker, once a read settles it, with that read's packet;
a sole subscriber whose read ran out taking a key back and settling gets it at that read;
a `--take` of an earlier build's pending wake waits for its key to settle and gets a packet built from that read, not the old one;
a key read again with other failed checks, its offer unread or its holder silent past its ack delay, goes to the next with a packet built from that read;
a resume while a missed key is back and settling printing nothing;
and reads of a missed key that no session can take building its packet once, then no more.
A session resumed while its wake's key is back and settling offered it at the read that settles it;
a read offering the wake to a reader whose delivery failed once its backoff is up, inside its ack delay;
the packet's footer naming the candidate the handoff would take, not one backed off, and a resumed holder's naming the one its ack timer then takes, not one tried before that left;
a read and a retry timer offering the wake to the candidate that missed it fewer times first;
an ack timer's handoff passing over a reader whose ack delay ran out, which goes `no ack`, and a decline's passing over a reader that exited;
a retry timer offering the wake to a session tried before whose delivery failed, once it resumed or its backoff is up;
a resume that took a missed wake keeping that wake's backoff cleared, so the wake comes back to it;
a session back live while another holds its wake,
or while the wake waits on a retry,
offered it at that timer,
its read before still letting it ack,
and so is one back a second time after its first resume printed it the wake and it timed out,
and one restarted while active in another pane,
in its own pane or in a new pane a subscribe recorded before its hook,
or in its own pane once the taker exited,
while the wake's offer back to it is in flight or its retry waits;
an unread offer in a failover retried once the first candidate is out of its backoff, at once when one is, never at once at an ack delay of 0;
and its retry waiting past a candidate whose ack delay ran out or runs out before its backoff, and, with none it could take, until each is out of its backoff.
The pop-up for a wake no session can take going once per wake key, so another key at that head pops up again, and that key does too once the PR closes and reopens;
and a wake no session has read popping up once when an unread offer, in a failover or at a read, backs its session off to the cap, its offers going on, where a wake another session read pops up nothing.
A PR closed and reopened: the close dropping its wakes,
so a `delivered` report from before it,
coming after the close and again after the reopen offered the key to its session anew,
records nothing and lets no one ack,
as does one whose `Owner` took its offer up in the second the reopened PR offered the key anew,
its time fractional or whole;
and a wake reopened inside its ack delay whose session's host replies delivered and types nothing going at that session's ack timer to the next session, or with none left `missed` with a pop-up.
README's known limits, each wake still reaching a live session or going missed with a pop-up: a take by a retry's target whose read ran out going missed and popping up the human;
a wake two sessions took going to the earlier taker, then to the later one an ack delay on;
a promoted push back to the wake's head answering nothing, so the wake fails over, where a push of another head answers it;
and a take first after the upgrade getting the earlier build's packet, the next session the rebuilt one.
A push of another head answering the wake only in a second after its send's, not in that second.
`Owner.offer` sending only while its key is the current one, offered to its own session with its `gen`, and that session has not declined, and sending the packet, the read and the session's place that read holds, not those it was queued with;
its read of the PR (`PR.offering`, run on the PR's state) under 10 kB though the PR keeps a 1 MB answered packet and a 100 kB decision;
and `PR.observe` of the live offer's key with other failed checks: at every point it awaits, a shared read that finds the new read finds the packet built from it.
