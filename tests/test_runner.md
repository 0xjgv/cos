`tests/test_runner.py`: `scripts/test.py` copied into a temp root, run on a `tests/` of its own.
A module with a passing and a failing `TestCase` class, a module that fails to import and a passing `.sh` file make four units: one per class, the broken module as one, the `.sh` file as one.
Every test of the passing class runs once, the run exits 1, and the output of each failed unit is printed.
`--list` prints those four names, sorted, one a line, runs nothing and writes no bytecode into either tree; with a filter, the units it keeps; with `--root <dir>`, the units of that tree's `tests/`; `--root` without `--list` is refused (exit 2).
A filter that names a unit runs that unit alone (`claim.sh`, not `xclaim.sh`), and any other runs each unit whose name holds it; `make test UNITS=<unit>` passes the unit to the runner.
With one unit at a time, the `.sh` files and `test_durable*` classes start first, by name, then the other classes by their test count, most first.
On SIGTERM the runner sends a running `.sh` unit SIGTERM, so the unit's EXIT trap runs, then prints the failures collected so far and exits 130.
A SIGKILL of the runner's process group, as `cos verify` sends an interrupted check that outlives its SIGTERM, ends its units too.
Test discovery's import of a module and the unit's both see only `PATH`, `LANG`, `LC_ALL`, `TMPDIR`, `COS_REQUIRE_DURABLE` (the runner's `PASSED`), the junk values, the runner's `PYTHONUSERBASE` and `uv cache dir`, and a `HOME` of their own that is removed when the process ends.
They also receive `COS_TEST_PYTHON`, the runner's Python executable, for shell tests that need its interpreter.
A real-looking `LEDGER_AS`, `LEDGER_DIR`, `REASON_NETWORK`, `COS_INVOKED_AS` or new variable in the runner's environment never reaches them.
Each workflow line that runs `make test` starts with `COS_REQUIRE_DURABLE=1`, so CI fails rather than skips the durable tests.
While other holders lock every slot in `~/.cache/cos-test-slots`, one per core, no unit starts; once one is free, the unit runs.
Each run here points `HOME` at its own temp dir, so it never takes the machine's slots.
