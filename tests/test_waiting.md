`tests/test_waiting.py`: `cos/bin/waiting.py`, the `cos teammate ask`s in flight, under a temp state root.
A held wait is live with its teammate, task, the ledger's real path (asked through a symlink) and start, and once its block ends it is gone, file and all.
`queue` counts the live waits on the same teammate that started earlier, and none on another teammate.
An ask held by a child process and killed with `SIGKILL` leaves its file, which `live` does not return, and the next ask on that teammate removes it.
No task, no ledger, or a state root that cannot be written records nothing, and the block still runs.
`current` is the newest live wait of the task in the ledger, started under `WAIT_S` before now: one exactly an hour old, another ledger's and another task's are none.
`line` names the teammate, the start in UTC as `HH:MM` and the queue.
`cos teammate ask` (`teammate.ask`, its answer stubbed) holds the asker's wait, from `LEDGER_AS` and `LEDGER_DIR`, while it answers and none after; an ask of no teammate records nothing.
