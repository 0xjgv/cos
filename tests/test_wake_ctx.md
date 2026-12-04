`python3.13 -m unittest tests.test_wake_ctx`: `PR` handlers and `Owner.offer` run on an in-memory Restate context at the times each step names, no `restate-server`, under the harness's Python (uv when this one lacks `restate-sdk`, skipped with neither), with a stub packet builder and pop-up.
`objects.load` rebuilding an earlier build's fields: at every point it awaits, a shared read of the state (`PR.get`, as `Owner.offer` makes) projects the same records, and the old fields are gone at the end;
an earlier build's `pending` of a key the last read had moved past offered again once a read comes back to that key and settles;
`PR.decide`, a ledger subscribe of a listed session and `PR.prune` building `wakes` from the old fields too;
`PR.report`'s first `delivered` at a fractional time arms the ack timer for the whole ack delay (`COS_ACK_S` 0.5), not less, and a `delivered` that reports after the deadline of a session offered its wake again inside its ack delay keeps that deadline, its timer due at once.
A due key that an answered key's read came between settles again before it goes;
a key back after a read with no flags, its checks still running, not handed out by a `--take` and offered, once a read settles it, with that read's packet;
a resume while a missed key is back and settling printing nothing;
and reads of a missed key that no session can take building its packet no more.
A session resumed while its wake's key is back and settling offered it at the read that settles it;
a read offering the wake to a reader whose delivery failed once its backoff is up, inside its ack delay;
the packet's footer naming the candidate the handoff would take, not one backed off;
a read and a retry timer offering the wake to the candidate that missed it fewer times first;
and an ack timer's handoff passing over a reader whose ack delay ran out, which goes `no ack`.
`Owner.offer` sending only while its key is the current one, offered to its own session with its `gen`, and that session has not declined.
