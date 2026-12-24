`tests/test_intervention.py` reconstructs three merged tasks from `docs/experiments/cross-family-review.corpus.json` in a scratch ledger.
It also retries a pending launch after a live worker reached active, review or blocked, checking the recorded build and digest, unchanged state and single launch.
Two reviews caught a failed launch leaving incorrect state before merge.
The chief lost its previous record in d08-k3 (PR #158), and a lead recorded a permission mode it never used in d11-k1 (PR #161).
The test assigns both lessons the class `failed-launch-record` and uses c01 (PR #182) as a control.
The report matches the sample in `docs/experiments/failed-launch-record.md`, finds two affected tasks in three without build stamps, counts no confirmed escapes, and leaves the ledger unchanged.

A second test starts two leads on scratch copies of the package with different build IDs under one release tag.
The first build fails to launch the second task, which succeeds on the second build and counts only there.
Each task records its build and the digest of the prompt file the launch used.
Setting an intervention on the second task brings a single occurrence of the class into the report.
Clearing the field removes the comparison and keeps both build records visible.
The scratch machine in `tests/lab.py` uses the real cos and ledger commands with a stub for Rex.
