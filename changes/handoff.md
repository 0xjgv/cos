`cos handoff <brief>` hands a brief that a session outside any lead wrote to its repo's chief, as one request on the repo's ledger keyed by the brief's name.
The request names the brief, its evidence, the sender and the overlap lines; a new one rings the live chief, or waits on the board for the chief's next start.
A second run finds the request and rings no one.
`cos handoff --where <name>` prints where to write the brief and its evidence, under the ledger's `briefs/`, and the brief's template; it refuses a name whose brief exists, so no thread writes over another's.
Before any write it refuses (exit 2) a brief out of the spec's shape, a brief not named `*.md`, a brief or evidence path outside the ledger's `briefs/`, a brief whose evidence holds no folder, a repo several ledgers share and a folder git cannot read.
A repo with no ledger on this machine exits 3, so the thread builds the change itself.
`cos handoff` finds a ledger whose chief `cos chief` registered before its first write; `cos flag` and `cos overlap` resolve a repo as before.
An open task that shares a path with the brief prints its overlap line, which goes into the request and never refuses.
The install links every skill cos ships, the `handoff` skill among them, into each Claude Code config cos launches from (`~/.claude`, `$CLAUDE_CONFIG_DIR`, `$COS_LEAD_CONFIG` and each `~/.claude-<account>`), where it linked only `teammates`.
