The `Stop` hook ends within its 5 s budget in all: an ingress or admin request's timeout now bounds the whole request,
from connect to the reply's last byte,
not each socket read,
so a restate-server that answers a part at a time no longer holds the hook past Codex's 10 s hook cap (measured 16.2 s before).
A wake `Owner.stop` names to a hook that gave up waiting is named again at the next stop: the hook's `stops.jsonl` rows, written once it has printed the reason, are the record of what it named, and it sends their PRs and keys to `Owner.stop` as `{seen}`.
An earlier build's hook sends no body, and `Owner.stop` marks its wakes as before; a hook of this build against an orchestrator not yet updated gets HTTP 400, logs one `hook.log` line and lets the stop stand, so update the orchestrator first.
The durable test harness waits until every restate partition answers an admin query, not only for `/health`, which fixes `test_durable_poller.BaseTests` failing with "partition N doesn't exist on this node" on a loaded machine.
