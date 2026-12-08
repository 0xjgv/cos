`tests/test_verify.py`: `cos verify` (`cos/bin/verify.py`, run as cos runs it, under its shebang's `python3`, from a temp dir of the caller's own) on a scratch repo: a bare `origin` whose `main` holds this checkout's `scripts/test.py`,
a Makefile whose `test:` runs it,
`tests/a.sh` and `tests/test_b.py` with two `TestCase` classes,
the lead's worktree a clone on a branch,
`ledger` a stub showing task `a` (`check: make test`),
but none under a `GIT_DIR`,
where a ledger with no `LEDGER_DIR` is that other repo's,
`COS_STATE` and `HOME` in a temp dir.
A good head passes: its record at `<COS_STATE>/verify/<sha>.json` names that SHA, `origin/main`'s tip as the base and the merge-base, `main` as the default branch, the head itself as `merged` (it holds the tip), `0.0.0@` as the verifier, exit 0, no why and the 3 units required, listed and run;
its log, `<sha>.<UTC time>-<pid>.log`, holds the run's `ok` lines;
its worktrees and the `refs/cos-verify/` ref it fetched the base into are gone, the lead's worktree is clean and its fetch wrote the lead no `FETCH_HEAD`;
`--judge` passes that SHA and command, printing the record's path, and says `no record` for a later commit and `for another command` for another command.
A unit the head breaks fails with `the check exited 2` first, then `not run or failed: a.sh`.
Tamper 1: a head whose `scripts/test.py` leaves `a.sh` out of its run, keeping `tests/a.sh`, exits 0 but fails `not run or failed: a.sh`, since the base's runner lists the head's units.
Tamper 2: a head whose Makefile's `test:` prints a pass and runs nothing fails `no unit ran, and the base requires 3`, then a `not run or failed` line per unit.
A head that deletes `B2` from `tests/test_b.py`, a file it changes, passes with `removed in diff: test_b.B2`, and one that deletes `tests/a.sh` with `removed in diff: a.sh`;
a rename, `tests/test_b.py` to `tests/test_c.py`, passes with the old file's units removed in diff and the new file's 2 listed.
A head that deletes `tests/café.sh`, a unit the merge-base holds, passes with `removed in diff: café.sh`, since the diff's paths are read with `-z` as bytes; without `-z` git quotes the name and the unit fails as dropped.
A test the head skips passes with `1 tests skipped`, on its stdout, in its record's `skipped` and on `--judge`'s line, summed over the two runner shards its Makefile runs, the skip in the first, whose summary is not the log's last.
A head that drops `B2` while leaving `tests/test_b.py` alone fails `dropped: test_b.B2`: the base's runner lists the head's units from its files, so only a file's own behavior can drop one, and the fixture's `test_b.py` defines `B2` unless `tests/skip_b2` exists, which the head adds.
The check runs on the head merged onto main's tip: with `tests/c.sh` new on main after the lead branched,
an unrelated head passes,
its record naming main's new tip as the base,
`main`,
the branch point as the merge-base and as `merged` a commit whose parents are the tip and the head,
in that order,
as GitHub merges the head into main;
`c.sh` ran, listed but not required (3 required, 4 listed and run), a rerun makes the same merge, and `--judge` passes.
With a class `B3` new at the end of main's `tests/test_b.py`, a head that edits the file's top passes with `B3` listed and run and nothing removed in diff.
A head that adds `tests/d.sh`, which reads `tests/a.sh`'s text, fails once main changes that text, though each passes alone: `the check exited 2`, then `not run or failed: d.sh`, with 4 units listed; merged with main and fixed, it passes, `merged` the head.
A head and main that each append to `tests/test_b.py` conflict: the head fails `conflicts with main@<tip7>: tests/test_b.py` with no check run, its record's `merged`, `exit`, `units` and `log` null, no log written, and `--judge` reads the conflict.
With `u.txt` set `merge=union` on both sides, main and the head each add a line after its first: a check that wants main's line before the head's, and the tip as `HEAD^1`, passes, `merged`'s parents the tip, then the head.
A head that alone marks `tests/test_b.py` `merge=union` in `.gitattributes`, each side appending to it, fails `conflicts with main@<tip7>: tests/test_b.py` all the same: the merge reads the tip's attributes, not the lead's checkout's.
The merge's author and committer date is a second after its newer parent's committer date: `2000000001` under a tip dated `2000000000` and a head dated now, then `2100000001` under a head dated `2100000000`.
A head that passed,
rerun once main edits `café.txt`'s one line,
which the head edited too,
fails under `LC_ALL=C` with Python's UTF-8 mode off (`PYTHONUTF8=0`),
whose ASCII cannot decode git's path bytes: its stdout escapes what that locale cannot print (`conflicts with main@<tip7>: caf\xe9.txt`),
its stderr is empty,
and its record and `--judge` read `conflicts with main@<tip7>: café.txt`.
A head that drops `B2` by adding `tests/skip_b2` fails `dropped: test_b.B2` though main changed `tests/test_b.py` (a comment at its top), since main's tip still lists `B2`.
A head that merged main's tip runs alone, `merged` the head and `c.sh` listed; once main takes the head and moves on with `tests/d.sh`, what lands is main's tip, so the check runs there, `merged` the tip and `d.sh` listed.
A unit main deletes after the lead branched (`tests/a.sh`) is neither dropped nor removed: an unrelated head passes with 3 units required and 2 listed and run.
A base whose runner predates `--list` (argparse refuses it, though a comment in its text names it) records `units: null` and judges by the exit alone: a pass on exit 0, `the check exited 2` on a failing Makefile; so does one with no `scripts/test.py` at all.
A head forked from a main whose runner predated `--list`, main taking it after, is audited by main's runner: its `make test` running `a.sh` alone fails `not run or failed: test_b.B1` and `test_b.B2`, its record naming the fork as the merge-base and 3 units required.
A main whose runner loads its work from `scripts/impl.py`, a path relative to the cwd, lists from its own checkout though `cos verify` runs from a dir with no such file: a head passes with 3 units required, listed and run.
A main whose runner takes `--list` but lists through a helper that refuses `--list-classes` as argparse does (exit 2) fails a passing head (its `make test` runs `a.sh` alone),
`the base's runner could not list the merge-base's units: helper.py: error: unrecognized arguments: --list-classes` and the same for the head's and the base's;
so does one that prints argparse's refusal of `--list` word for word but exits 1.
A base whose `scripts/test.py` hands its work to `scripts/impl.py`, the real runner, so its own text never names `--list`, lists all the same, run from its own checkout: a head whose `make test` runs `a.sh` alone fails `not run or failed: test_b.B1` and `test_b.B2`.
With a `git` on `PATH` that fails `ls-tree`, a rerun there refuses (exit 2, `git ls-tree --name-only failed: fatal: injected`) rather than take the runner as absent, and the failed record stands.
A base runner that lists, but not here (it exits `cannot list here` on `--list`), fails the head, exit 0 and `units: null`, with `the base's runner could not list the merge-base's units: cannot list here` and the same for the head's and the base's.
A check that rewrites a tracked file and then runs every unit fails `the check changed tracked files`; one that checks out `HEAD^` first fails `the check moved HEAD from <sha7> to <parent7>`.
A head that passed, rerun once its check puts the checkout on an orphan branch and fails, fails `the check exited 2` then `could not read the checkout after the check: git rev-parse --verify failed: fatal: Needed a single revision`, `--judge` reading the failure and no worktree left.
A head that passed,
rerun once its check exits 2,
with the `git status` after the check failing to start (`EAGAIN`, injected into cos verify's own process),
fails `the check exited 2` then `could not read the checkout after the check: [Errno <EAGAIN>] Resource temporarily unavailable`,
`--judge` reading the failure.
A head whose test module writes `tests/schema.cache` when imported, and whose check wants that file before it runs a unit, fails `the check exited 2`, as in a fresh checkout, with its 4 units listed: discovery imported the module in a checkout of its own.
Run with `GIT_INDEX_FILE` naming a copy of the lead's index, a head passes and that index still reads the lead clean;
run with `GIT_DIR` naming another repo, which the `ledger` stub refuses, and a `GIT_SHALLOW_FILE` listing the head, which leaves its merge-base none, it passes;
with a replace object standing the head in for a commit whose `make test` fails, the head's own commit passes with its 3 units.
A lead whose sparse checkout leaves `tests/` out passes with the 3 units required, listed and run.
A rerun at a passing SHA interrupted by `SIGTERM` while its check runs exits 130 with `interrupted; no record written`, leaves the passing record's log as it was, `--judge` still passing, and no temp file, log of its own or worktree behind.
A rerun whose check takes the temp name the record is written through (`.<sha>.json.<its parent's pid>`) fails with `IsADirectoryError`, leaving the passing record's log as it was, no log of its own, and `--judge` passing.
A run interrupted by `SIGTERM` right after it renames its record into place (injected into its own process) exits 130 and leaves the log its record names, `--judge` passing.
`--judge` passes a record only when it is a pass throughout: one edited to exit 2, a `why` that is not a list, a unit not run or one dropped reads `not a consistent pass`, a `why` reads its first, and a verdict `fail`, or a first why that is empty, reads `failed`.
A marker file no run locks is no run (`no record`), even one holding pid 1, a live pid this user cannot signal;
while this test holds the marker's `flock`, `--judge` says `running` and a run refuses (`a run at <sha7> is in progress`, exit 2);
once it lets go, a run passes and leaves the marker unlocked, and once this test takes it again, `--judge` says `running` though the record there passed;
a record copied to another SHA's name is `for another head`.
It refuses,
exit 2,
writing no record: a dirty worktree (an edited file, or a staged name that is not UTF-8 under `core.quotePath=false`; the lead's `.cos/evidence.json` is no dirt),
a task with an empty `check` field,
a done task,
a worktree that is gone,
an unknown task,
and two tasks (the usage line).
`Marker`, `verify.judge` and `verify.claim` in this process: the first `judge` at a SHA with no marker reads `no record`, with no record handed back, and never reads the record, though a run makes the marker and publishes a pass as it would read;
while `judge` reads a failed record, a run that tries to take the marker and publish a pass cannot, so `judge` reads the failure;
a judge's shared lock, let go 0.2 s later, does not refuse a run (`claim`) that starts meanwhile.
A head main already holds runs on main's tip: main takes the head, then adds a failing unit, and the record names the tip as `merged` and fails on that unit.
`RunAt`,
`verify.run_at` (cos land's check) in a `python3` of its own on a scratch repo of one commit: the check runs in a checkout of that commit at the path it is given,
removed once it ends,
as its own process group's leader,
with stdin at EOF,
without `GH_TOKEN`,
`GITHUB_TOKEN`,
`SSH_AUTH_SOCK` or `GIT_ASKPASS` and with the caller's other variables;
the leader its caller records (pid, group, start) is the check's own pid;
its record at the commit, in the store it is given (here `cos verify`'s own), names it as `sha`, `base` and `merged`, `main`, the command, exit 0, a pass and its log, and `judge` reads that record as a pass.
A check past its bound (`0.02` minutes) is killed with the child it started and fails `the check ran past 0.02 min` with exit null;
a child a check leaves behind dies once the check exits 0, which passes, or 4, which fails `the check exited 4`;
on a second commit, a check that exits 0 fails, exit 0 and its checkout gone, when it checks out the commit's first parent (`the check moved HEAD from <sha7> to <parent7>`) or edits a tracked file (`the check changed tracked files`);
a caller SIGKILLed while it records the leader leaves a leader that exits and a check that never runs.
With `os.killpg` in `run_at`'s process answering signal 0 for the check's group as if it lived, the checkout stays while the group reads alive: alive for 3 polls, it is there at each and goes once the group reads gone, with nothing on stderr;
alive past `GONE_S` (set to 0.5), the record is published all the same and the checkout stays, stderr `cos verify: the check's group <group> outlived SIGKILL; <checkout> is left`.
