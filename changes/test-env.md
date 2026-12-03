`scripts/test.py` runs each unit on an allowlisted environment: `PATH`, `LANG`, `LC_ALL`, `TMPDIR`, a temp `HOME` of its own and the junk values the Makefile used to export, so a variable a chief or lead sets (a real `LEDGER_DIR`, `REASON_NETWORK`) can no longer leak into a test.
Running `scripts/test.py` directly now gets the same isolation as `make test`.
