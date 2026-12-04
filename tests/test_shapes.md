`python3.13 -m unittest tests.test_shapes`: a stored subscriber entry against `ingress.Subscriber`, with no `restate-server`: a full entry reads back as written;
an entry lacking any one field but `conv` reads back with every field at its declared type, its `owner` its conversation, its `person` its address's machine and its `cwd` its worktree;
and the writer, `objects.subscriber()`, run under the harness's Python (uv when this one lacks `restate-sdk`, skipped with neither), writes exactly the type's fields at their types.
`ingress.wakes_of`, one rule per field an earlier build kept the wakes in: a stored `wakes` read back as written, whatever old field is beside it, and none with no field;
a `delivered` key `answered` by its session (`how: legacy`, its head the key's sha);
a `pending` in each phase its key's live offer with the same `gen` (`offered`, `retry`, and `held`, read by its session, for `delivered` or no phase), sent to its session at its `at`, with the `wake` packet;
a `pending` to no subscriber (an earlier build's lead `Owner`) `stale`, so the next read offers it again;
`missed` `missed`, read by the session it was delivered to;
and `backoff` on its key, each session in it sent the wake.
