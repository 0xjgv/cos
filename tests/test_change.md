`tests/test_change.py`: a change's key and state, pure, with no `gh` and no Restate.
`prstate.change_key` and `change_ref`, the one parser of a change's key: a PR URL in each spelling a caller takes (capitals, a trailing `/`, a query, a fragment, one holding another PR's URL, a sub-path, a leading zero) has one key, owner and repo in lowercase, with its parts;
a compare key (`https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`) is its own key, base and branch keeping their case, with its six parts.
Both refuse a value that is no string, `http`, no scheme, a trailing space, PR 0, eleven digits, an owner with a dot, a `.` or `..` segment anywhere (`%2E%2e` too), and an issue, tree or GitLab URL.
They refuse a compare key that is not canonical (owner or repo in capitals), has no fragment or more after it, or names a task or ledger outside the ledger's names.
They refuse a base or branch with `..`, `//`, a leading or trailing `/` or `.`, or a character outside `[A-Za-z0-9._/-]`.
`prstate.github_facts`, the GitHub source of a change's facts, returns exactly `FACTS` (the test PR 2's land source reuses) for an open, a merged and a bare node, `number` None for one with none;
the state holds each fact by its name;
`base_oid` is GitHub's `baseRefOid` and `base_sha` the base branch's head;
`changes_on_head` is one boolean, from each reviewer's latest opinion on the head, else the review decision, and drives `changes-requested`.
`prstate.derive(facts, prior, now)`: a head with no checks waits `NO_CHECKS_S` from its first read so (no prior), still waits a second before, is ready at it, waits again at a new head and after a read with checks between;
a lifecycle-only prior (no sha) carries neither wait;
only checks GitHub never started for billing (`BLOCKED`) count as none;
the grace is an open change's alone (merged and closed: `close`, no wait);
the grace changes no `wake_key`, of a clean, a conflicting and a threaded head;
`flags_since` is kept while one head stays flagged, more flags included, and starts over at a new head, at flags new on a clean head and for an earlier build's read with none;
none with no flags.
`change.read` derives as the PR object's observe does from the same facts, prior and clock (flags, `ready`, `next`, `wake_key`), for a green, a no-checks, a conflicting and a merged PR, passing its `timeout` to `gh`;
a partial reply keeps each PR that parsed, None for a null one and for one `github_facts` cannot parse, which stderr names;
a compare key reads None with nothing asked of GitHub, and a failed read None;
`python3 change.py read` of an unread key exits 1 with one stderr line and prints nothing.
