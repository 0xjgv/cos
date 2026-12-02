`make test` runs each `tests/*.sh` and each unittest class as its own process, one per core, through `scripts/test.py` (`-j N` sets how many; arguments pick units by name, as in `scripts/test.py durable claim.sh`), and prints each failed unit's output at the end.
`tests/cos-start.sh` is five files that share `tests/cos-start.bash`, and the tests' stub servers, doorbell clock and side-pane grace no longer wait on real time.
Eleven tests and ten shell cases that repeated another test are gone; `.cos/report.md` on the PR lists each with the test that covers it.
