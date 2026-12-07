`tests/test_change.py`: a change's key and state, pure, with no `gh` and no Restate.
`keys.change_key` and `change_ref`, the one parser of a change's key: a PR URL in each spelling a reader takes (capitals, a trailing `/`, a query, a fragment, one holding another PR's URL, a sub-path, leading zeros up to 20 digits) has one key, owner and repo in lowercase, with its parts;
a key an earlier build's parser took (an underscore or a dot in its owner, 20 digits) has its key still;
a compare key (`https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`) is its own key, base and branch keeping their case, with its six parts, a nested ref git takes (`topic/sub.lockx`, `a/b.c/d`) included.
Both refuse a value that is no string, `http`, no scheme, a trailing space, PR 0, 21 digits, an owner outside `[\w.-]`, a `.` or `..` segment anywhere (`%2E%2e` too), and an issue, tree or GitLab URL.
They refuse a compare key that is not canonical (owner or repo in capitals), has no fragment or more after it, or names a task or ledger outside the ledger's names.
They refuse a base or branch with `..`, a trailing `.`, a character outside `[A-Za-z0-9._/-]`, or a `/`-separated part that is empty, starts with `.` or ends in `.lock` (`topic/./sub`, `topic/.draft/sub`, `topic/archive.lock`).
With `strict`, `change_ref` takes a PR URL exactly as GitHub writes one and a compare key, and refuses every other spelling a reader takes (capitals in its scheme and host, a trailing `/`, a query, a fragment, a sub-path, a leading zero, an owner with an underscore or a dot).
`prstate.github_facts`, the GitHub source of a change's facts, returns exactly `FACTS` (the test PR 2's land source reuses) for an open, a merged and a bare node, `number` None for one with none;
the state holds each fact by its name;
`base_oid` is GitHub's `baseRefOid` and `base_sha` the base branch's head;
`changes_on_head` is one boolean, from each reviewer's latest opinion on the head, else the review decision, and drives `changes-requested`.
`prstate.derive(facts, prior, now)`: a head with no checks waits `NO_CHECKS_S` from its first read so (no prior), still waits a second before, is ready at it, waits again at a new head and after a read with checks between;
a lifecycle-only prior (no sha) carries neither wait;
only checks GitHub never started for billing (`BLOCKED`) count as none;
the grace is an open change's alone (merged and closed: `close`, not ready, and no wait started);
a change closed at its head keeps that head's wait, unsettled, and reopened there is ready as before it closed, while a closed read of a new head, or an open read with checks, keeps none;
facts with no lifecycle (state None or not one of `PR_STATES`) or no head (sha None) derive no state (`ValueError`);
the grace changes no `wake_key`, of a clean, a conflicting and a threaded head;
`flags_since` is kept while one head stays flagged, more flags included, and starts over at a new head, at flags new on a clean head and for an earlier build's read with none;
none with no flags.
`change.read` derives as the PR object's observe does from the same facts, prior and clock (flags, `ready`, `next`, `wake_key`), for a green, a no-checks, a conflicting and a merged PR, passing its `timeout` to `gh`;
a partial reply keeps each PR that parsed, None for a null one and for one `github_facts` cannot parse, which stderr names;
facts that derive no state (a head but no lifecycle) read None, which stderr names, the other keys kept;
a compare key reads None with nothing asked of GitHub, one whose branch spells a PR's URL too, and a failed read None;
a key is read by its kind as a whole: a PR URL in capitals asks for that PR, and a tree URL for its branch's open PRs whatever the branch holds;
its default clock is read once the facts are (a read that ends past the wait is ready), an explicit `now` kept.
`python3 change.py read` of a compare key or of no change key exits 1 with one stderr line saying which and prints nothing; `python3 change.py key` prints a URL's change key, and exits 1 with one stderr line for no change key.
