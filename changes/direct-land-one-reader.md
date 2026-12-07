A change's state has one derivation, `prstate.derive(facts, prior, now)`, on the facts `prstate.github_facts` reads from GitHub.
`PR.observe` derives from the facts the poller sends it, and those `cos decide` sends right after a merge, and `cos/bin/change.py`'s `read` derives for `cos pr`, `cos board --live`, `cos evidence`, `cos close`, `cos start --recover` and the resume checks.
`PR.observe` takes `{facts, cycle}` and fails an earlier build's `{s, cycle}` terminally, so update `cos serve` with `cos install-launchd --refresh`, which drains Restate first.
A head's no-checks wait stays in the PR object's `no_checks` key, as before; `cos board --live` reads that key beside `last`, so it derives each PR as `PR.observe` does, and a PR reopened at the head its wait began on resumes that wait on the board too.
A change's key has one parser, `cos/bin/keys.py`'s `change_key` and `change_ref`, which also takes a change's compare key, `https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`;
the ledger and `when.py` load it by its path, so a malformed `COS_NO_CHECKS_S`, `COS_SETTLE_MAX_MIN` or `COS_POLL_S` stops no `ledger` verb.
`ledger set pr=` and `ledger decide --pr` take a compare key besides a PR URL exactly as GitHub writes one, each stored as given; as before, they take owner and repo in capitals and refuse any other spelling, an owner with a dot, PR 0 and a number over 10 digits.
`cos evidence` matches the evidence's `pr` to the task's PR or GitHub's URL by key, so another spelling of the task's PR passes; `python3 cos/bin/change.py key <url>` prints a URL's key.
`cos pr <url>` takes the task that recorded the URL as given, else the one task whose PR has its key.
`cos pr`, `cos watch`, `cos unwatch` and `cos ack` read a target that is a compare key as no PR, even when its branch spells a PR's URL, and a target with a scheme the parser refuses as no PR (`.../pull/2/../3`, `http://`, a compare URL with no fragment);
only a target with no scheme (`github.com/o/r/pull/3`) has a PR URL found inside it.
Readers refuse a URL holding a backslash, which a browser reads as `/`, and a compare key whose base or branch is `HEAD` or has a `/`-separated part starting with `-`.
A resume check that finds the lead's PR in a listing with a state other than open, merged or closed reads that state as unknown, so the lead is not resumed.
A `when` PR term is kept as its key and `cos watches` labels show owner and repo in lowercase.
A task PR that is no PR URL (an old ledger's bare number) reads as unread: `cos evidence` and `cos close` refuse it.
`cos close`, `cos evidence` and `cos start --recover` give `change.py read`'s reason when a PR cannot be read (`change: no read of <PR>`, `change: <key> is a compare key; nothing reads one yet`, `change: <value> is no change key`), no longer gh's own error.
