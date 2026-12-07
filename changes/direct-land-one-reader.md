A change's state has one derivation, `prstate.derive(facts, prior, now)`, on the facts `prstate.github_facts` reads from GitHub.
`PR.observe` derives from the facts the poller sends it, and `cos/bin/change.py`'s `read` derives for `cos pr`, `cos board --live`, `cos evidence`, `cos close`, `cos start --recover` and the resume checks.
`PR.observe` takes `{facts, cycle}` and fails an earlier build's `{s, cycle}` terminally, so update `cos serve` with `cos install-launchd --refresh`, which drains Restate first.
The `PR` object no longer writes its `no_checks` key (its `last` keeps `no_checks_since`), so a PR closed and reopened at the same head waits its 2 minutes with no checks again.
A PR's key has one parser, `prstate.change_key` and `change_ref`, which also takes a change's compare key, `https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`.
`ledger set pr=` and `ledger decide --pr` store a PR URL's key, owner and repo in lowercase, for spellings they refused (capitals, a trailing `/`, a sub-path, a query, a fragment), and keep a compare key; they now refuse an owner with a dot, PR 0 and a number over 10 digits.
A `when` PR term and `cos watches` labels show owner and repo in lowercase.
A task PR that is no PR URL (an old ledger's bare number) reads as unread: `cos evidence` and `cos close` refuse it.
`cos close` and `cos evidence` say `gh read of <PR> failed` when GitHub cannot be read, and `cos start --recover` shows `state unknown: change: no read of <PR>`, no longer gh's own error.
