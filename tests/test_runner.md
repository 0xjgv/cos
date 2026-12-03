`tests/test_runner.py`: `scripts/test.py` copied into a temp root, run on a `tests/` of its own.
A module with a passing and a failing `TestCase` class, a module that fails to import and a passing `.sh` file make four units: one per class, the broken module as one, the `.sh` file as one.
Every test of the passing class runs once, the run exits 1, and the output of each failed unit is printed.
A filter that names a unit runs that unit alone (`claim.sh`, not `xclaim.sh`), and any other runs each unit whose name holds it; `make test UNITS=<unit>` passes the unit to the runner.
With one unit at a time, the `.sh` files and `test_durable*` classes start first, by name, then the other classes by their test count, most first.
On SIGTERM the runner sends a running `.sh` unit SIGTERM, so the unit's EXIT trap runs, then prints the failures collected so far and exits 130.
A SIGKILL of the runner's process group, as the canary sends past its limit, ends its units too.
