`tests/test_waiting.py`: `cos/bin/waiting.py`, the `cos teammate ask`s in flight, in ledgers under a temp state root.
A held wait is live with its teammate, its ledger's folder name, its lead and start, its file in the ledger's `teammate-waits/<teammate>/` holding only the lead and the start, and once its block ends it is gone, file and all.
A ledger renamed while the ask runs carries its wait, reported under its new name, and the wait is dead once the ask ends.
`queue` counts the live waits on the same teammate that started earlier, from any ledger, and none on another teammate.
A ledger reached twice, through a symlink beside it, lists each wait under both names and queues each file once.
A ledger whose listing raises `OSError` drops only its own waits, and the other ledger's are still live.
An ask held by a child process and killed with `SIGKILL` leaves its file, which `live` does not return, and the next ask on that teammate removes it.
The next ask removes a staging file no one holds that is over a minute old, and keeps one 30 seconds old and one a live ask holds.
A staging file removed between its open and its lock (another ask's sweep) is made once more, so the wait is live with its start, and gone once its block ends.
No lead, no ledger, a ledger whose folder is gone (not made again) or a ledger path that is a file records nothing, and the block still runs.
`current` is the newest live wait of the lead in the ledger, matched by the folder's name, started under `WAIT_S` before now: one exactly an hour old, another ledger's and another lead's are none.
`line` names the teammate, the start in UTC as `HH:MM` and the queue.
`cos teammate ask` (`teammate.ask`, its answer stubbed) holds the asker's wait, from `LEDGER_AS` and `LEDGER_DIR`, while it answers and none after;
a wait whose write fails, its flush failing again at close, leaves the ask's exit status and stderr as they were and no file behind;
an ask of no teammate records nothing.
