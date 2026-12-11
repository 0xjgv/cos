`tests/test_wakes_store.py`: `wakes.db` as processes of their own share it, on a temp state root with a stub `reason-network`.
While another connection holds the file's write lock,
six SessionStart resume hooks (`cos claim-hook`) for subscribers of one PR,
four `cos watch` runs on four other PRs and one pass (`wakes.tick`, its GitHub reads all failing, its outside reaching nothing) queue on it,
then race for it at once when it goes: each exits 0 and no hook logs to `.sessions/hook.log`,
the PR lists each of the six active at its own cwd,
the pass's failed read moved that PR's next read on,
and each watched PR holds its one subscriber.
Two SessionStart resume hooks of one session, queued on the lock, print its missed wake once, and then two of its Stop hooks at once refuse the stop once and write one `stops.jsonl` row.
Twenty-four processes that make the file at once each write their row.
A `cos watch` and a pass run with `LEDGER_DIR` at a ledger outside the state root write `<COS_STATE>/wakes.db` and lock `<COS_STATE>/wakes.lock`, and make nothing beside that ledger.
`cos wakes` on a PR due a read whose stub `gh` fails exits 1 with a last line `cos wakes: <path>: database is locked` while another connection holds the lock past its 5 s.
`cos wakes` exits 1 with `cos wakes: <path>: unable to open database file` when a directory stands at the file's path.
