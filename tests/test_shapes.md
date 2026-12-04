`python3.13 -m unittest tests.test_shapes`: a stored subscriber entry against `ingress.Subscriber`, with no `restate-server`: a full entry reads back as written;
an entry lacking any one field but `conv` reads back with every field at its declared type, its `owner` its conversation, its `person` its address's machine and its `cwd` its worktree;
and the writer, `objects.subscriber()`, run under the harness's Python (uv when this one lacks `restate-sdk`, skipped with neither), writes exactly the type's fields at their types.
`ingress.wakes_of`, one rule per field an earlier build kept the wakes in, built at a given time (the migration's): a stored `wakes` read back as written, whatever old field is beside it, and none with no field;
a `delivered` key `answered` by its session (`how: legacy`, its head the key's sha), sent it at the migration's time;
a `pending` of the last read's key in each phase its key's live offer with the same `gen` (`offered`, `retry`, and `held`, read by its session, for `delivered` or no phase), sent to its session at its `at`, with the `wake` packet;
its `tried` sessions sent it at its `at` too;
a `pending` of a key the last read moved past, or with no last read, `stale`, still sent to its sessions at its `at`;
a subscriber's stored push of another head at or after its `at` answering it (`how: push`), and one from before or of its own head not;
a `pending` to no subscriber (an earlier build's lead `Owner`) `stale`, so the next read offers it again;
`missed` `missed`, read by the session it was delivered to, sent it at the migration's time, so its stored push from before answers nothing;
and `backoff` on its key, each session in it sent the wake at the migration's time.
