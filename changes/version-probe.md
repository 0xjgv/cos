`cos doctor` reports a machine on another `cos` build than the orchestrator, instead of leaving its wakes to fail with no error as #134's did.
The endpoint serves a stateless `Cos.version` handler that returns the build it runs, `{version, commit}`, and uses no Restate operation or state; it gets one attempt, so a probe while the endpoint is down fails at once instead of retrying and holding the refresh's drain.
On every other machine `cos doctor` and `cos doctor --alert` compare this install's commit with the one the orchestrator's ingress returns, and a difference is a problem line and a pop-up within 15 minutes.
On the orchestrator they compare the running endpoint's commit with the installed one, which differ when `cos serve` kept its old code after an update, as under a LaunchDaemon whose file changed until the admin's commands run.
An endpoint older than the probe, whose ingress answers 404, counts as another build; an ingress or endpoint that does not answer does not, as its own check reports it.
They compare commits, since every build between two tags reports one version: `scripts/package.sh` already stamped the commit, `<hash>-dirty` from a checkout with uncommitted changes to tracked files.
A hash that one clone abbreviates longer than the other is the same commit.
`AGENTS.md` gains the update rules this stack makes true: one reader for stored subscriber entries,
handlers free to change their Restate operations but delayed-send targets kept for 7 days,
the orchestrator first with deliver changes the previous host can still answer,
and launches that name `cos <command>`.
