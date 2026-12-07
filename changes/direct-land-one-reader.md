A change's state has one derivation, `prstate.derive(facts, prior, now)`, on the facts `prstate.github_facts` reads from GitHub.
`PR.observe` derives from the facts the poller sends it, and those `cos decide` sends right after a merge, and `cos/bin/change.py`'s `read` derives for `cos pr`, `cos board --live`, `cos evidence`, `cos close`, `cos start --recover` and the resume checks.
`PR.observe` takes `{facts, cycle}` and fails an earlier build's `{s, cycle}` terminally, so after installing this release on each machine, run `cos install-launchd --refresh` there for `cos serve` (it drains Restate first) and restart every `cos queue --serve` running there.
A merge made from a `cos queue --serve` page that was not restarted still happens,
but the read it sends right after is refused: Restate records that `PR.observe` as a failed invocation that writes nothing,
and the PR's end notice waits for the Poller's next successful read of that PR,
with no deadline.
`PR.observe` derives from the facts alone, so a derived field an envelope carries (`no_checks_since`, `ready`) seeds nothing, and refuses facts with an empty head, leaving its stored state as it was.
A head's no-checks wait stays in the PR object's `no_checks` key, as before; `cos board --live` reads that key beside `last`, so it derives each PR as `PR.observe` does, and a PR reopened at the head its wait began on resumes that wait on the board too.
`cos board --live` shows a PR's merged `last` over a later read that is not merged, as `PR.observe` keeps it, no longer that read.
A change's key has one parser, `cos/bin/keys.py`'s `change_key` and `change_ref`, which also takes a change's compare key, `https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`;
the ledger and `when.py` load it by its path, so a malformed `COS_NO_CHECKS_S`, `COS_SETTLE_MAX_MIN` or `COS_POLL_S` stops no `ledger` verb.
`ledger set pr=` and `ledger decide --pr` take a compare key besides a PR URL exactly as GitHub writes one, each stored as given; as before, they take owner and repo in capitals and refuse any other spelling, an owner with a dot, PR 0 and a number over 10 digits.
`cos evidence` matches the evidence's `pr` to the task's PR or GitHub's URL by key, so another spelling of the task's PR passes; `python3 cos/bin/change.py key <url>` prints a URL's key.
`cos pr <url>` takes the task that recorded the URL as given, else the one task whose PR has its key.
`cos pr`, `cos watch`, `cos unwatch` and `cos ack` read a target whole: one with a scheme as given, one that starts with `github.com/` or `www.github.com/` with `https://` before it, and no other;
so a compare key is no PR, even when its branch spells a PR's URL, nor is a URL the parser refuses (`.../pull/2/../3`, `http://`, `ftp://`, a compare URL with no fragment, `www.github.com/...`), and no PR URL is found inside other text any more (`see https://github.com/o/r/pull/3` names no PR).
Readers refuse a URL holding a backslash, which a browser reads as `/`, and a compare key whose base or branch is `HEAD` or has a `/`-separated part starting with `-`.
Of the PRs GitHub's listing of a pushed branch returns, the poller takes only one open at a head, past one that is not.
A resume check that lists a PR of the lead's repository and branch with no head, or with a state other than open, merged or closed whatever its head, reads the lead's PR as unknown, so the lead is not resumed.
A `when` PR term is kept as its key, a PR URL holding a backslash is refused as such, and `cos watches` labels show owner and repo in lowercase.
A task PR that is no PR URL (an old ledger's bare number) reads as unread: `cos evidence` and `cos close` refuse it.
`cos close`, `cos evidence` and `cos start --recover` give `change.py read`'s reason when a PR cannot be read (`change: no read of <PR>`, `change: <key> is a compare key; nothing reads one yet`, `change: <value> is no change key`), no longer gh's own error.
