A stored subscriber entry has one shape, `Subscriber` in `cos/bin/ingress.py`, and one reader, `ingress.subscribers()`, which passes each entry through `ingress.upgrade()`.
An entry lacking a field reads it with the writer's own value,
and three fields an earlier build wrote otherwise read through a rule in `ingress.UPGRADES`: a missing or `<ledger>/<task>` owner as the entry's conversation,
a missing or empty person as its address's machine,
and a missing or empty cwd as its worktree.
The person rule is the #137 fallback, moved from `location()`, which now only projects the entry's person, pane and cwd.
`Branch.prune`, `Poller.tick` and `cos claim-hook`'s session lookup read entries through `ingress.subscribers()` too, so the hook, like the handlers, counts only a conversation's first entry.
A read rewrites nothing: an upgraded entry is stored at the next write a handler already makes, and no handler's sequence of Restate operations changed.
A field added to the writer, `objects.subscriber()`, with no matching field in the type, or a field in the type with no default or rule, fails `tests/test_shapes.py`.
