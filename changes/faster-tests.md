`make test` runs faster with the same test coverage, and `cos` commands start and run with fewer redundant imports and subprocess calls.
`cos.cli`, `cos.ledger.cli`, `review_queue.py` and `watches.py` defer heavy imports until needed; `cos decide`, `cos memory sync` and `install.sh` skip redundant reads and subprocesses.
`scripts/test.py` wakes on `SIGCHLD` to refill slots immediately, reuses `UV_CACHE_DIR` when already set and caches passing unit runtimes in `~/.cache/cos-test-times.json` to schedule the slowest units first.
The test harnesses cache read-only executable stubs by content in `tests/stubs.py`, clone template repos with copy-on-write on macOS, split `test_twice.KilledStart` from `Killed`, and avoid redundant interpreter spawns in `tests/claim.sh` and `tests/test_ledger.py`.
