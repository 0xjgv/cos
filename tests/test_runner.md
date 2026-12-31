`tests/test_runner.py`: `scripts/test.py` copied into a temp root, run on a `tests/` of its own.
A module with a passing and a failing `TestCase` class, a module that fails to import and a passing `.sh` file make four units: one per class, the broken module as one, the `.sh` file as one.
Every test of the passing class runs once, the run exits 1, and the output of each failed unit is printed.
`--list` prints those four names, sorted, one a line, runs nothing and writes no bytecode into either tree; with a filter, the units it keeps; with `--root <dir>`, the units of that tree's `tests/`; `--root` without `--list` is refused (exit 2).
A filter that names a unit runs that unit alone (`claim.sh`, not `xclaim.sh`), and any other runs each unit whose name holds it; `make test UNITS="<unit>..."` passes each to the runner.
A filter that keeps no unit is refused (exit 2, `no unit matches <filter>`, naming each such filter and no other), alone, beside filters that keep units, and with `--list`, and nothing runs or is listed.
With one unit at a time and no timing cache, the `.sh` files start first, by name, then the other classes by their test count, most first.
A passing run saves each passing unit's elapsed seconds atomically in `~/.cache/cos-test-times.json`, so the next run in the same `HOME` starts the slowest cached units first; a failing unit is not saved, `--list` writes no cache, and a corrupt or non-dict cache falls back to the default order.
When `UV_CACHE_DIR` is already set in the runner's environment, the runner forwards it without spawning `uv cache dir`.
Each unit runs in a process group of its own.
The hanging unit here prints a line, then waits on two children, one that SIGTERM ends and one that ignores it, as that one's own child does; its EXIT trap kills neither.
On SIGTERM, with a SIGHUP, a SIGINT and a second SIGTERM right after it, which change nothing, the runner sends each running unit's group SIGTERM, so a `.sh` unit's EXIT trap runs, then SIGKILL, so none of the unit's children is left.
It prints the failures collected so far, then each running unit under `===== INTERRUPTED <unit> (after <seconds>s)` with its output so far, counts them and the units not started (`1 units (interrupted: 2 running, 1 not started)`), names them on an `INTERRUPTED:` line after `FAILED:`, and exits 130;
a unit not started never runs.
A unit that ended while the runner was stopped, before its SIGTERM, is no interrupted unit: it passes or fails as it ended (`2 units (interrupted: 0 running, 0 not started), 1 failed`), with no `INTERRUPTED` line.
A unit that ignores SIGTERM and is past its timeout when the runner is interrupted fails as timed out, not as interrupted, and the unit after it never runs.
The runner's `run`, called in this process with stand-in units and three free slots, starts no unit after a signal that comes as the first one starts, and reports that one as interrupted.
A unit still running `--timeout` seconds after it started is ended the same way: it prints `FAIL <seconds>s <unit> (timed out after <timeout> s)`,
fails under `===== FAIL <unit> (timed out after <timeout> s)` with its output so far,
and the run goes on (exit 1) with the next unit on the slot it held,
the only one free,
which finds none of that group still running.
`--help` names the default, 900, and `--timeout 0`, `-1` and `nan` are refused (exit 2) before any unit runs.
A passing unit that leaves a child running passes, and the next unit finds the child gone.
A SIGKILL of the runner's process group, as `cos verify` sends an interrupted check that outlives its SIGTERM, reaches no unit's group, and ends each all the same, the two children too.
Test discovery's import of a module and the unit's both see only `PATH`, `LANG`, `LC_ALL` and `TMPDIR` (the runner's `PASSED`), the junk values, the runner's `PYTHONUSERBASE` and `uv cache dir`, and a `HOME` of their own that is removed when the process ends.
A real-looking `LEDGER_AS`, `LEDGER_DIR`, `REASON_NETWORK`, `COS_INVOKED_AS` or new variable in the runner's environment never reaches them.
While other holders lock every slot in `~/.cache/cos-test-slots`, one per core, no unit starts; once one is free, the unit runs.
Each run here points `HOME` at its own temp dir, so it never takes the machine's slots.
