`tests/test_intervention.py` starts two leads on scratch copies of the package with different build IDs under one release tag.
Each task records its build and the digest of the prompt file the launch used.
Setting an intervention on the second task brings a single occurrence of the class into the report.
Clearing the field removes the comparison and keeps both build records visible.
The scratch machine in `tests/lab.py` uses the real cos and ledger commands with a stub for Rex.
