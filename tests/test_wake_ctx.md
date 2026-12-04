`python3.13 -m unittest tests.test_wake_ctx`: `PR` handlers and `Owner.offer` run on an in-memory Restate context at the times each step names, no `restate-server`, under the harness's Python (uv when this one lacks `restate-sdk`, skipped with neither), with a stub packet builder and pop-up.
`objects.load` rebuilding an earlier build's fields: at every point it awaits, a shared read of the state (`PR.get`, as `Owner.offer` makes) projects the same records, and the old fields are gone at the end;
an earlier build's `pending` of a key the last read had moved past offered again once a read comes back to that key and settles;
`PR.decide`, a ledger subscribe of a listed session and `PR.prune` building `wakes` from the old fields too;
and `PR.report`'s first `delivered` at a fractional time arms the ack timer for the whole ack delay (`COS_ACK_S` 0.5), not less.
