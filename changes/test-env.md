`scripts/test.py` runs each unit, and test discovery, on an allowlisted environment: `PATH`, `LANG`, `LC_ALL`, `TMPDIR` and the junk values the Makefile used to export.
Each unit gets a temp `HOME` of its own; Python's user site and uv's cache stay the runner's.
A variable a chief or lead sets (a real `LEDGER_DIR`, `REASON_NETWORK`) can no longer leak into a test, and running `scripts/test.py` directly gets the same isolation as `make test`.
Every `scripts/test.py` on a machine shares one budget of a slot per core (`~/.cache/cos-test-slots`), so N leads' `cos check` runs and the canary share the cores instead of each starting one unit per core.
The durable harness waits up to 120 s, not 15 s, for a machine's `cos teammate host` to start listening.
