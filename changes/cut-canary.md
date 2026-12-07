The canary is gone: `cos serve` on the orchestrator no longer runs the installed `cos check` on the cos repo's main every 15 minutes.
An orchestrator still on the old version switches the canary off first with `cos machine --write --auto-canary off`,
then waits until `<state root>/.canary/running` is gone or the process group whose id it starts with has exited,
then updates: each command a pass runs has its own process group,
which a `cos serve` restart leaves running,
and only the next pass held it to the pass's one-hour limit.
`cos doctor` no longer prints the canary's last pass or its switch, and `cos doctor --alert` no longer files `canary:<sha7>:<verdict>` or `canary:unfetched` items for the cos ledger's chief.
`cos machine --write --auto-canary` is refused as an unknown option, and `COS_AUTO_CANARY` and `COS_SRC` are no longer read.
A `machine.json` that still holds `auto_canary` reads as before, and the next `cos machine --write` drops the key.
`cos serve` removes the `.sweeps/canary` stamp at start, so `cos doctor` does not report the canary as a late loop.
Files a past run left under `<state root>/.canary/` are no longer read or written, and nothing deletes them.
