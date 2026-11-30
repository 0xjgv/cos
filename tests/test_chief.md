`tests/test_chief.py`: `cos chief`'s thin launch (claude with its model and name, `cos.md` appended and the caller's arguments, the default ledger `cos-<repo dir>` under `XDG_STATE_HOME`, `LEDGER_AS=driver`, `COS_ROLE=chief` and no `COS_PROFILE`),
a new chief run with a `--session-id` it records in `.sessions/chiefs/` with its ledger,
a resumed one recorded by its `--resume` id,
`--continue` recording none,
a second session on one ledger not refused,
with no SessionStart hook in its settings and nothing written to the ledger,
and `cos chief` sending nothing to a stub ingress.
