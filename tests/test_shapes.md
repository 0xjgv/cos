`python3.13 -m unittest tests.test_shapes`: a stored subscriber entry against `ingress.Subscriber`, with no `restate-server`: a full entry reads back as written;
an entry lacking any one field but `conv` reads back with every field at its declared type, its `owner` its conversation, its `person` its address's machine and its `cwd` its worktree;
and the writer, `objects.subscriber()`, run under the harness's Python (uv when this one lacks `restate-sdk`, skipped with neither), writes exactly the type's fields at their types.
`ingress.wakes_of`, the records an earlier build's fields build, the same whatever the time, the last read or the subscribers' pushes: a stored `wakes` read back as written, whatever old field is beside it, and none with no field;
a `delivered` key `answered` by its session (`how: legacy`, its head the key's sha), with no send or read;
a `pending` key, in any phase, to any session, of the last read's key or not, `stale` with its key's `wake` packet and no send, read or backoff, though `delivered` names it too;
a `missed` key `stale` with its own packet;
and `wake` giving its packet to its own key alone, while `backoff` goes.
