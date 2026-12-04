`tests/test_verify.py`: `cos verify` (`cos/bin/verify.py`, run as cos runs it, under its shebang's `python3`) on a scratch repo: a bare `origin` whose `main` holds this checkout's `scripts/test.py`,
a Makefile whose `test:` runs it,
`tests/a.sh` and `tests/test_b.py` with two `TestCase` classes,
the lead's worktree a clone on a branch,
`ledger` a stub showing task `a` (`check: make test`),
`COS_STATE` and `HOME` in a temp dir.
A good head passes: its record at `<COS_STATE>/verify/<sha>.json` names that SHA, `origin/main`'s tip as the base and the merge-base, `0.0.0@` as the verifier, exit 0, no why and the 3 units required, listed and run;
its log holds the run's `ok` lines;
its two worktrees and the `refs/cos-verify/` ref it fetched the base into are gone, the lead's worktree is clean and its fetch wrote the lead no `FETCH_HEAD`;
`--judge` passes that SHA and command, printing the record's path, and says `no record` for a later commit and `for another command` for another command.
A unit the head breaks fails with `the check exited 2` first, then `not run or failed: a.sh`.
Tamper 1: a head whose `scripts/test.py` leaves `a.sh` out of its run, keeping `tests/a.sh`, exits 0 but fails `not run or failed: a.sh`, since the base's runner lists the head's units.
Tamper 2: a head whose Makefile's `test:` prints a pass and runs nothing fails `no unit ran, and the base requires 3`, then a `not run or failed` line per unit.
A head that deletes `B2` from `tests/test_b.py`, a file it changes, passes with `removed in diff: test_b.B2`, and one that deletes `tests/a.sh` with `removed in diff: a.sh`;
a rename, `tests/test_b.py` to `tests/test_c.py`, passes with the old file's units removed in diff and the new file's 2 listed.
A test the head skips passes with `1 tests skipped`, on its stdout, in its record's `skipped` and on `--judge`'s line, summed over the two runner shards its Makefile runs, the skip in the first, whose summary is not the log's last.
A head that drops `B2` while leaving `tests/test_b.py` alone fails `dropped: test_b.B2`: the base's runner lists the head's units from its files, so only a file's own behavior can drop one, and the fixture's `test_b.py` defines `B2` unless `tests/skip_b2` exists, which the head adds.
A unit main gains after the lead branched is not required: with `tests/c.sh` new on main, an unrelated head passes with nothing dropped, its record naming main's new tip as the base and the branch point as the merge-base;
with a class `B3` new in main's `tests/test_b.py`, a head that edits `tests/test_b.py` too passes with no `removed in diff: test_b.B3`.
A base whose runner's text has no `--list` (as every base before `cos verify`; asked to list, it would fail) records `units: null` and judges by the exit alone: a pass on exit 0, `the check exited 2` on a failing Makefile.
A base whose runner holds `--list` but cannot list here (it imports a module beside it, which the copy `cos verify` runs lacks) fails the head, exit 0 and `units: null`, with `the base's runner could not list the merge-base's units: ModuleNotFoundError: ...` and the same for the head's.
A check that rewrites a tracked file and then runs every unit fails `the check changed tracked files`; one that checks out `HEAD^` first fails `the check moved HEAD from <sha7> to <parent7>`.
Run with `GIT_INDEX_FILE` naming a copy of the lead's index, a head passes and that index still reads the lead clean; with a replace object standing the head in for a commit whose `make test` fails, the head's own commit passes with its 3 units.
A lead whose sparse checkout leaves `tests/` out passes with the 3 units required, listed and run.
A rerun at a passing SHA interrupted by `SIGTERM` while its check runs exits 130 with `interrupted; no record written`, leaves the passing record's log as it was, `--judge` still passing, and no temp file or worktree behind.
`--judge` passes a record only when it is a pass throughout: one edited to exit 2, a `why` that is not a list, a unit not run or one dropped reads `not a consistent pass`, a `why` reads its first, and a verdict `fail` reads `failed`.
A marker file no run locks is no run (`no record`), even one holding pid 1, a live pid this user cannot signal;
while this test holds the marker's `flock`, `--judge` says `running` and a run refuses (`a run at <sha7> is in progress`, exit 2);
once it lets go, a run passes and leaves the marker unlocked, and once this test takes it again, `--judge` says `running` though the record there passed;
a record copied to another SHA's name is `for another head`.
It refuses, exit 2, writing no record: a dirty worktree (an edited file; the lead's `.cos/evidence.json` is no dirt), a task with an empty `check` field, a done task, a worktree that is gone, an unknown task, and two tasks (the usage line).
