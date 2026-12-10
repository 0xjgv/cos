`tests/test_directory.py`: `cos directory` (`cos/directory.py`), run through `cos` on the real ledger over temp ledgers, with Reason, `gh`, rex-agents, Rex and `wt-impl` faked and a `wakes.db` seeded under the scratch state root.
A lead `cos start` launches records its native worker and the conversation that assigned it, with its profile, and shows offline while Reason lists no session for it.
The task records the Claude worker's permission mode when it is not `bypassPermissions`, keeps it when a record lacks the key, and clears it on `bypassPermissions`.
A worker record that changes during a relaunch leaves the owner as assigned until the task remembers the new worker, which then shows with its harness, profile and Reason address, the old assignment kept in its history and the PR's last read shown.
`cos close` on a merged PR records a legacy worker's conversation on the task before it removes the record, and the archived entry still names it.
An ended task's PR stays in the working log until a last read confirms it closed or merged, moves to `--archive` then with its history, and back when a read finds it open; a `wakes.db` that cannot be read (bytes that are not SQLite) shows the PR's state as unavailable.
`--all` lists every ledger: a legacy owner with no recorded conversation shows as unknown, a task with no PR has none, and the human view names each; Reason down leaves an owner unknown.
Reads write no file, a seeded `wakes.db` included, and call neither `gh` nor anything of Reason, rex-agents or Rex but a read; a malformed ledger exits 1 with the other ledger's entries and an error naming it.
A solo task shows its role and a replaced owner keeps the old one in its history; a task whose PR and lead change answers for its old PR with the old conversation and for the new lead with the new one.
A request is no entry, open or dropped.
The subscribers of the PR and Branch docs in `wakes.db` show with the owner marked,
the address Reason resolves beside the recorded one and the pending wake,
with no timeline link,
in JSON and the human view,
for a PR target or all with no target (the loop's own `Loop` row not among them),
and none under `--archive` while open;
a PR whose last read is closed or merged is archived though its doc holds no `ended`, and a task target shows its PR's subscribers.
A `wakes.db` that cannot be read shows as an error naming it and the cause beside the ledger entries and leaves the exit status alone.
