`python3.13 -m unittest tests.test_wake_ctx`: `PR` handlers run on an in-memory Restate context, no `restate-server`, under the harness's Python (uv when this one lacks `restate-sdk`, skipped with neither).
`objects.load` rebuilding an earlier build's live offer: at every point it awaits, a shared read of the state (`PR.get`, as `Owner.offer` makes) finds the offer and its `gen`, and the old fields are gone at the end;
and `PR.report`'s first `delivered` at a fractional time arms the ack timer for the whole ack delay (`COS_ACK_S` 0.5), not less.
