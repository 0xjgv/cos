`tests/test_chief.py`: `cos chief`'s thin launch (claude with its model and name, `cos.md` appended and the caller's arguments, the default ledger `cos-<repo dir>` under `XDG_STATE_HOME`, `LEDGER_AS=driver`, `COS_ROLE=chief` and no `COS_PROFILE`),
a second session on one ledger not refused,
with no SessionStart hook in its settings and nothing written to the ledger,
and `cos chief` sending nothing to a stub ingress.

The Herdr cases check that `cos chief --hc` starts a named chief with the caller's Claude configuration, registers its SessionStart hook, and attaches from the caller's Rex pane.
They check the missing-viewer check before launch, the reattach address after viewer failure, and preservation of a custom Rex pane label.
They check parent and lead routes in `cos tell`, refusal of incomplete routes, and verification of the parent conversation on the local core.
