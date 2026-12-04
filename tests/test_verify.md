`tests/test_verify.py`: `cos verify` (`cos/bin/verify.py`, run as cos runs it, under its shebang's `python3`) on a scratch repo: a bare `origin` whose `main` holds this checkout's `scripts/test.py`,
a Makefile whose `test:` runs it,
`tests/a.sh` and `tests/test_b.py` with two `TestCase` classes,
the lead's worktree a clone on a branch,
`ledger` a stub showing task `a` (`check: make test`),
`COS_STATE` and `HOME` in a temp dir.
A good head passes: its record at `<COS_STATE>/verify/<sha>.json` names that SHA, `origin/main`'s tip as the base, `0.0.0@` as the verifier, exit 0, no why and the 3 units required, listed and run;
its log holds the run's `ok` lines;
its two worktrees and its `.running` marker are gone and the lead's worktree is clean;
`--judge` passes that SHA and command, printing the record's path, and says `no record` for a later commit and `for another command` for another command.
A unit the head breaks fails with `the check exited 2` first, then `not run or failed: a.sh`.
Tamper 1: a head whose `scripts/test.py` leaves `a.sh` out of its run, keeping `tests/a.sh`, exits 0 but fails `not run or failed: a.sh`, since the base's runner lists the head's units.
Tamper 2: a head whose Makefile's `test:` prints a pass and runs nothing fails `no unit ran, and the base requires 3`, then a `not run or failed` line per unit.
A head that deletes `B2` from `tests/test_b.py`, a file it changes, passes with `removed in diff: test_b.B2`, and one that deletes `tests/a.sh` with `removed in diff: a.sh`.
A head that drops `B2` while leaving `tests/test_b.py` alone fails `dropped: test_b.B2`: the base's runner lists the head's units from its files, so only a file's own behavior can drop one, and the fixture's `test_b.py` defines `B2` unless `tests/skip_b2` exists, which the head adds.
A base whose runner has no `--list` (as every base before `cos verify`) records `units: null` and judges by the exit alone: a pass on exit 0, `the check exited 2` on a failing Makefile.
A live run's marker (this test's pid) makes `--judge` say `running` and a second run refuse (`a run at <sha7> is in progress`, exit 2); a dead pid's marker is no run (`no record`), and the next run replaces it and removes it when done; a record copied to another SHA's name is `for another head`.
It refuses, exit 2, writing no record: a dirty worktree (an edited file; the lead's `.cos/evidence.json` is no dirt), a task with an empty `check` field, a done task, a worktree that is gone, an unknown task, and two tasks (the usage line).
