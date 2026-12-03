`scripts/test.py` runs each unit on an allowlisted environment: `PATH`,
`LANG`,
`LC_ALL`,
`TMPDIR`,
a temp `HOME` of its own (Python's user site and uv's cache stay the runner's) and the junk values the Makefile used to export,
so a variable a chief or lead sets (a real `LEDGER_DIR`, `REASON_NETWORK`) can no longer leak into a test.
Running `scripts/test.py` directly now gets the same isolation as `make test`.
The durable harness waits up to 120 s, not 15 s, for a machine's `cos teammate host` to start listening, as a loaded `make test` took longer.
Every `scripts/test.py` on a machine shares one budget of a slot per core, so N leads' `cos check` runs share the cores instead of each starting one unit per core.
